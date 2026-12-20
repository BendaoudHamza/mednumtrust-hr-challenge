"""Report metrics that the harness does not give (traceability #5, #8, #9, #10), on one finished harness run.

    python eval/measure/open_items.py --run DIR --session-prefix RUNID [--endpoint http://127.0.0.1:8000] [--skip-chat]

DIR is the --out folder of eval/evaluate.py (responses and scores). RUNID is the run id the harness put in front of the
session ids (seen in app.interactions). Needs ADMIN_DATABASE_URL (reads app.interactions and app.doc_chunks) and the
environment of the tests (rag.retrieve, core.ollama). Prints JSON; writes nothing.

  #5  NL2SQL: retrieval level (exact / clause / expanded / none) of each SQL item, its score per level, and exact-set
      match of the generated SQL against the gold SQL (clause by clause with sqlglot; values kept, aliases dropped).
  #8  Table questions: score of the dev items that need a table of a document, and of the document answers whose
      best passage is a table.
  #10 Faithfulness: share of the figures of a document answer found in the passages it was given (or in the question).
      Relevance: cosine of question and answer (bge-m3), next to the same cosine for the reference answers.
  #9  Reformulation: FOLLOW_UPS below, written for this measurement (not blind). Turn 1 sets the topic, turn 2 is
      elliptical. Turn 2 goes through /chat; document recall is measured for the raw turn 2 and for the rewrite.
"""

import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import psycopg
import sqlglot
from sqlglot import exp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "solution"))

# Invented pairs for #9: (turn 1, turn 2, the document that answers turn 2). Not taken from any evaluation set.
FOLLOW_UPS = [
    (
        "Comment se passe la période d'essai ?",
        "Et le premier jour, je dois apporter quoi ?",
        "RH-Politiques/Guide_Onboarding_Nouveaux_Arrivants.pdf",
    ),
    (
        "Quels sont les plafonds de remboursement des repas en déplacement ?",
        "Et pour le train, quelle classe ?",
        "Finance/Note_Frais_Deplacements_2026.pdf",
    ),
    (
        "Qui peut faire du télétravail ?",
        "Et combien de jours par semaine ?",
        "RH-Politiques/Politique_Teletravail_v3_2026.pdf",
    ),
    (
        "Combien de jours de congés payés acquiert-on par mois ?",
        "Et les jours d'ancienneté, ça commence quand ?",
        "RH-Politiques/Politique_Conges_Absences_2026.pdf",
    ),
    (
        "What is the internal mobility policy?",
        "And is relocation supported?",
        "Intranet/careers/internal-mobility.html",
    ),
    (
        "Quel est le budget formation par salarié ?",
        "Et le CPF, comment je l'utilise ?",
        "Intranet/catalogue-formations.html",
    ),
    (
        "Quelles sont les règles sur les mots de passe ?",
        "Et l'IA générative, j'ai le droit ?",
        "Intranet/charte-informatique.html",
    ),
    (
        "Peut-on accepter un cadeau d'un fournisseur ?",
        "Et pour signaler un problème, je fais comment ?",
        "Intranet/code-de-conduite.html",
    ),
    (
        "Qui est l'organisme assureur de la complémentaire santé ?",
        "Et la portabilité, elle dure combien de temps ?",
        "RH-Accords/Accord_Mutuelle_Prevoyance_2025_SCAN.pdf",
    ),
    (
        "Comment fonctionne la révision annuelle des salaires ?",
        "Et pour les stagiaires, quelle gratification ?",
        "RH-Politiques/Grille_Salariale_et_Remuneration_2026.pdf",
    ),
    (
        "What happens if I am on sick leave?",
        "And for paternity leave, how many days?",
        "RH-Politiques/Politique_Conges_Absences_2026.pdf",
    ),
    (
        "Quels sont les comités transverses de l'entreprise ?",
        "Et la direction, comment est-elle organisée ?",
        "Direction/Organigramme_Gouvernance_2026.pdf",
    ),
    (
        "Quelles sont les plages de joignabilité en télétravail ?",
        "Et l'équipement, qui le fournit ?",
        "RH-Politiques/Politique_Teletravail_v3_2026.pdf",
    ),
    (
        "Comment demander une avance de frais ?",
        "Et le délai pour soumettre mes notes ?",
        "Finance/Note_Frais_Deplacements_2026.pdf",
    ),
]
TABLE_SUBCATEGORIES = {"table_pdf"}
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def load_run(folder):
    folder = Path(folder)
    name = folder.name
    responses = {}
    for line in (
        (folder / f"{name}_responses.jsonl").read_text(encoding="utf-8").splitlines()
    ):
        row = json.loads(line)
        responses[row["id"]] = row["response"]
    scores = {
        i["id"]: i
        for i in json.loads(
            (folder / f"{name}_scores.json").read_text(encoding="utf-8")
        )["items"]
    }
    questions = {
        q["id"]: q
        for q in map(
            json.loads,
            (ROOT / "eval/questions_dev.jsonl")
            .read_text(encoding="utf-8")
            .splitlines(),
        )
    }
    return questions, responses, scores


# ---------------------------------------------------------------------------------------------------- #5
def clauses(sql, dialect):
    """-> {clause: frozenset of normalised parts}, or None when the query does not parse."""
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except (sqlglot.errors.ParseError, sqlglot.errors.TokenError):
        return None
    tree = tree.copy()
    for column in tree.find_all(exp.Column):
        column.set(
            "table", None
        )  # aliases and qualifiers differ between writers, not the meaning
    for alias in list(tree.find_all(exp.Alias)):
        alias.replace(alias.this)

    def norm(node):
        return node.sql(dialect="postgres").lower().replace('"', "")

    select = tree.find(exp.Select)
    if select is None:
        return None
    where = select.args.get("where")
    conjuncts = []
    if where is not None:
        stack = [where.this]
        while stack:
            node = stack.pop()
            if isinstance(node, exp.And):
                stack += [node.left, node.right]
            else:
                conjuncts.append(norm(node))
    group = select.args.get("group")
    order = select.args.get("order")
    return {
        "select": frozenset(norm(e) for e in select.expressions),
        "from": frozenset(t.name.lower() for t in tree.find_all(exp.Table)),
        "where": frozenset(conjuncts),
        "group": frozenset(norm(e) for e in group.expressions)
        if group
        else frozenset(),
        "order": frozenset(norm(e) for e in order.expressions)
        if order
        else frozenset(),
    }


def nl2sql_metrics(con, questions, responses, scores, prefix):
    rows = con.execute(
        "SELECT session_id, debug->'nl2sql'->>'level', debug->'nl2sql'->>'mode' FROM app.interactions "
        "WHERE session_id LIKE %s AND debug ? 'nl2sql' AND debug->'nl2sql' <> 'null'::jsonb",
        (prefix + "-%",),
    ).fetchall()
    by_session = {s.split("-", 1)[1]: (level, mode) for s, level, mode in rows}
    items, per_level = [], defaultdict(list)
    for qid, q in questions.items():
        if q["category"] not in ("nl2sql", "hybrid") or q.get("gold_sql") in (
            None,
            "None",
        ):
            continue
        level, mode = by_session.get(q["session"], (None, None))
        score = scores.get(qid, {}).get("score")
        per_level[level or "not logged"].append(score or 0.0)
        gold, ours = (
            clauses(q["gold_sql"], "sqlite"),
            clauses((responses.get(qid) or {}).get("sql") or "", "postgres"),
        )
        parts = {
            k: (gold is not None and ours is not None and gold[k] == ours[k])
            for k in ("select", "from", "where", "group", "order")
        }
        items.append(
            {
                "id": qid,
                "level": level,
                "mode": mode,
                "score": score,
                "exact_set": all(parts.values()),
                **parts,
            }
        )
    n = len(items)
    return {
        "n": n,
        "level_share": {k: f"{len(v)}/{n}" for k, v in sorted(per_level.items())},
        "score_by_level": {
            k: round(sum(v) / len(v), 3) for k, v in sorted(per_level.items())
        },
        "exact_set_match": f"{sum(i['exact_set'] for i in items)}/{n}",
        "clause_match": {
            k: f"{sum(i[k] for i in items)}/{n}"
            for k in ("select", "from", "where", "group", "order")
        },
        "items": items,
    }


# ---------------------------------------------------------------------------------------------------- #8 and #10
def chunk_text(con, ids):
    if not ids:
        return {}
    return {
        c: (t or "") + "\n" + (s or "") + "\n" + (x or "")
        for c, t, s, x in con.execute(
            "SELECT chunk_id, title, section, text FROM app.doc_chunks WHERE chunk_id = ANY(%s)",
            (ids,),
        )
    }


def figures(text):
    return {
        n.replace(",", ".").rstrip("0").rstrip(".") if "." in n.replace(",", ".") else n
        for n in NUMBER.findall(text or "")
    }


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b)) / (
        math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    )


def document_metrics(con, questions, responses, scores):
    from core import ollama

    rows, tables = [], []
    for qid, q in questions.items():
        r = responses.get(qid) or {}
        if (
            q["category"] not in ("rag", "hybrid")
            or r.get("refused")
            or r.get("needs_clarification")
            or not r.get("sources")
        ):
            continue
        ids = [x["chunk_id"] for x in r.get("retrieved") or []]
        texts = chunk_text(con, ids)
        context = (
            "\n".join(texts.values())
            + "\n"
            + q["question"]
            + "\n"
            + json.dumps(r.get("sql_result") or "")
        )
        found = figures(r["answer"])
        grounded = {f for f in found if f in figures(context)}
        best_is_table = bool(ids) and bool(
            con.execute(
                "SELECT is_table FROM app.doc_chunks WHERE chunk_id = %s", (ids[0],)
            ).fetchone()[0]
        )
        rows.append(
            {
                "id": qid,
                "figures": len(found),
                "grounded": len(grounded),
                "unsupported": sorted(found - grounded),
                "score": scores.get(qid, {}).get("score"),
                "table_question": q.get("subcategory") in TABLE_SUBCATEGORIES,
                "best_is_table": best_is_table,
                "question": q["question"],
                "answer": r["answer"],
                "reference": None
                if q.get("reference_answer") in (None, "None")
                else q["reference_answer"],
            }
        )
    vectors = ollama.embed(
        [
            x
            for r in rows
            for x in (r["question"], r["answer"], r["reference"] or r["answer"])
        ]
    )
    for i, r in enumerate(rows):
        q, a, ref = vectors[3 * i : 3 * i + 3]
        r["relevance"] = round(cosine(q, a), 3)
        r["relevance_reference"] = round(cosine(q, ref), 3) if r["reference"] else None
    with_figures = [r for r in rows if r["figures"]]
    refs = [
        r["relevance_reference"] for r in rows if r["relevance_reference"] is not None
    ]
    table_q = [r for r in rows if r["table_question"]]
    table_best = [r for r in rows if r["best_is_table"]]
    tables = {
        "table_questions": f"{sum((r['score'] or 0) >= 1 for r in table_q)}/{len(table_q)} fully right",
        "table_questions_mean_score": round(
            sum(r["score"] or 0 for r in table_q) / len(table_q), 3
        )
        if table_q
        else None,
        "answers_with_a_table_as_best_passage": f"{sum((r['score'] or 0) >= 1 for r in table_best)}/{len(table_best)} fully right",
    }
    return {
        "n_document_answers": len(rows),
        "faithfulness_figures": f"{sum(r['grounded'] for r in rows)}/{sum(r['figures'] for r in rows)} figures found in the passages",
        "answers_fully_grounded": f"{sum(r['grounded'] == r['figures'] for r in with_figures)}/{len(with_figures)} answers with figures",
        "relevance_mean": round(sum(r["relevance"] for r in rows) / len(rows), 3),
        "relevance_min": min(r["relevance"] for r in rows),
        "relevance_reference_mean": round(sum(refs) / len(refs), 3) if refs else None,
        "tables": tables,
        "items": [
            {k: v for k, v in r.items() if k not in ("question", "answer", "reference")}
            for r in rows
        ],
    }


# ---------------------------------------------------------------------------------------------------- #9
def reformulation(endpoint, user):
    import httpx
    from rag.retrieve import retrieve

    out = []
    with httpx.Client(base_url=endpoint, timeout=120) as client:
        for n, (first, second, gold) in enumerate(FOLLOW_UPS, 1):
            session = f"measure-reform-{os.getpid()}-{n}"
            client.post(
                "/chat", json={"message": first, "session_id": session, "user": user}
            ).raise_for_status()
            answer = (
                client.post(
                    "/chat",
                    json={"message": second, "session_id": session, "user": user},
                )
                .raise_for_status()
                .json()
            )
            rewritten = answer.get("rewritten_question") or second
            row = {"n": n, "rewritten": rewritten != second}
            for label, text in (("raw", second), ("rewrite", rewritten)):
                passages, _ = retrieve(text)
                docs = list(dict.fromkeys(p.source_id for p in passages))
                row[label] = {f"r@{k}": gold in docs[:k] for k in (1, 3, 5)}
            out.append(row)
    n = len(out)
    summary = {
        label: {
            k: f"{sum(r[label][k] for r in out)}/{n}" for k in ("r@1", "r@3", "r@5")
        }
        for label in ("raw", "rewrite")
    }
    return {
        "n": n,
        "rewritten": f"{sum(r['rewritten'] for r in out)}/{n}",
        "recall": summary,
        "items": out,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    parser.add_argument("--session-prefix", required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000")
    parser.add_argument("--skip-chat", action="store_true")
    args = parser.parse_args()
    questions, responses, scores = load_run(args.run)
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        report = {
            "nl2sql_5": nl2sql_metrics(
                con, questions, responses, scores, args.session_prefix
            ),
            "documents_8_10": document_metrics(con, questions, responses, scores),
        }
    if not args.skip_chat:
        report["reformulation_9"] = reformulation(
            args.endpoint, {"employee_id": 43, "role": "employee"}
        )
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
