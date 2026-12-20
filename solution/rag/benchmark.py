"""Retrieval benchmark: python -m rag.benchmark [--variants ...] [--out file.json]

Questions:
- dev: the document questions of eval/questions_dev.jsonl that stand alone (gold = source files);
- ingestion: the 30 questions of solution/ingestion/benchmark_questions.jsonl (gold = source file and evidence text);
- negatives: questions the documents do not answer (written by us, each topic checked absent from the chunks).

Metrics as eval/evaluate.py computes them: the retrieved list deduplicated by file name, then recall@k, MRR, nDCG@10.
Plus evidence@k (the evidence text of an ingestion question is in one of the k first passages) and, for calibration,
the best relevance score of every question, answerable or not.
"""

import argparse
import json
import math
import os
import statistics
import time
from pathlib import Path

from rag import retrieve

REPO = Path(__file__).resolve().parents[2]
NEGATIVES = [
    "Quelle est la politique de congé sabbatique chez MedNumTrust ?",
    "Combien de jours peut-on placer sur le compte épargne-temps ?",
    "L'entreprise propose-t-elle des places en crèche ?",
    "Existe-t-il un plan d'actionnariat salarié ou des stock-options ?",
    "Quelle est la prime de cooptation quand on recommande un candidat ?",
    "Ai-je droit à une voiture de fonction ?",
    "Is there a gym membership reimbursement?",
    "Comment se passe une rupture conventionnelle ?",
    "Quels sont les horaires de la cantine ?",
    "À partir de combien d'années reçoit-on la médaille du travail ?",
    "What is the company car policy?",
]
STANDALONE = ("DOC-", "HYB-", "OVR-001", "MEM-001a", "FAIR-")


def basename(path):
    return path.rsplit("/", 1)[-1].lower()


def questions():
    dev = []
    for line in (REPO / "eval" / "questions_dev.jsonl").read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        if q["gold_sources"] and q["id"].startswith(STANDALONE):
            dev.append(
                {
                    "id": q["id"],
                    "set": "dev",
                    "question": q["question"],
                    "role": q["role"],
                    "gold": {basename(s) for s in q["gold_sources"]},
                    "key_facts": q["key_facts"],
                    "lang": q.get("answer_lang") or q["lang"],
                }
            )
    ing = []
    path = REPO / "solution" / "ingestion" / "benchmark_questions.jsonl"
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        q = json.loads(line)
        ing.append(
            {
                "id": q["id"],
                "set": "ingestion",
                "question": q["question"],
                "role": "employee",
                "gold": {basename(q["source_id"])},
                "evidence": q.get("evidence"),
            }
        )
    neg = [{"id": f"NEG-{i:02d}", "set": "negative", "question": t, "role": "employee", "gold": set()} for i, t in enumerate(NEGATIVES, 1)]
    return dev + ing + neg


def scores(ranking, gold):
    files = list(dict.fromkeys(basename(s) for s in ranking))
    out = {f"recall@{k}": len(gold & set(files[:k])) / len(gold) for k in (1, 3, 5, 10)}
    out["mrr"] = next((1 / (i + 1) for i, f in enumerate(files) if f in gold), 0.0)
    dcg = sum(1 / math.log2(i + 2) for i, f in enumerate(files[:10]) if f in gold)
    out["ndcg@10"] = dcg / sum(1 / math.log2(i + 2) for i in range(min(len(gold), 10)))
    return out


HYDE = (
    "Write the passage of a French HR policy of the company that answers this question, in 2 or 3 sentences, in "
    "French. Invent plausible figures if needed: the passage is only used to search."
)


def hypothetical(question):
    from core import ollama

    text, _ = ollama.chat(HYDE, question, max_tokens=120, temperature=0)
    return f"{question}\n{text}"


def run(variant, items, search_text=None):
    os.environ["RAG_STRATEGY"] = variant["strategy"]
    retrieve.SEARCH = variant.get("search", "hybrid")
    rows = []
    for it in items:
        start = time.perf_counter()
        text = (search_text or {}).get(it["id"])
        dense = hypothetical(it["question"]) if variant.get("hyde") else None
        _, debug = retrieve.retrieve(
            it["question"],
            role=it["role"],
            top_k=10,
            rerank=variant["rerank"],
            corrective=variant.get("corrective", False),
            search_text=text,
            dense_text=dense,
        )
        ms = (time.perf_counter() - start) * 1000
        cands = debug["candidates"]
        best = max((c.get("rerank", c.get("dense", 0.0)) for c in cands), default=0.0)
        row = {"id": it["id"], "set": it["set"], "ms": ms, "best": best, "corrective": debug.get("corrective")}
        if it["gold"]:
            row |= scores([c["source_id"] for c in cands], it["gold"])
            if it.get("evidence"):
                texts = _texts([c["chunk_id"] for c in cands[:10]])
                wanted = _norm(it["evidence"])
                row["evidence@5"] = float(any(wanted in _norm(t) for t in texts[:5]))
                row["evidence@10"] = float(any(wanted in _norm(t) for t in texts))
        rows.append(row)
    return rows


def _norm(text):
    from nl2sql.text import fold

    return " ".join(fold(text).split())


def _texts(ids):
    from core.database import pool

    with pool("app").connection() as con:
        found = dict(con.execute("SELECT chunk_id, text FROM app.doc_chunks WHERE chunk_id = ANY(%s)", (ids,)).fetchall())
    return [found.get(i, "") for i in ids]


def summary(rows):
    out = {}
    for name in ("dev", "ingestion"):
        part = [r for r in rows if r["set"] == name]
        if part:
            keys = [k for k in part[0] if k.startswith(("recall", "mrr", "ndcg", "evidence"))]
            out[name] = {k: round(statistics.mean(r[k] for r in part if k in r), 3) for k in keys}
    out["p50_ms"] = round(statistics.median(r["ms"] for r in rows))
    out["p95_ms"] = round(sorted(r["ms"] for r in rows)[int(0.95 * (len(rows) - 1))])
    out["best_answerable"] = sorted(round(r["best"], 3) for r in rows if r["set"] != "negative")
    out["best_negative"] = sorted(round(r["best"], 3) for r in rows if r["set"] == "negative")
    return out


VARIANTS = {
    "section": {"strategy": "section", "rerank": False},
    "section+rerank": {"strategy": "section", "rerank": True},
    "fixed": {"strategy": "fixed", "rerank": False},
    "fixed+rerank": {"strategy": "fixed", "rerank": True},
    "section+hyde": {"strategy": "section", "rerank": False, "hyde": True},  # experiment only
    # Ablation of the search (report measurements): one search alone, with and without the cross-encoder.
    **{
        f"{strategy}:{search}{'+rerank' if rerank else ''}": {"strategy": strategy, "rerank": rerank, "search": search}
        for strategy in ("section", "fixed")
        for search in ("dense", "full_text")
        for rerank in (False, True)
    },
}


def answers(items, corrective=True):
    """End to end through rag.answer: status, latency, refusal reason, whether the answer holds its facts."""
    import importlib
    from nl2sql.text import fold

    rag_answer = importlib.import_module("rag.answer")
    os.environ["RAG_CORRECTIVE"] = "1" if corrective else "0"
    retrieve.CORRECTIVE = corrective
    rows = []
    for it in items:
        start = time.perf_counter()
        user = {"employee_id": 35, "role": it["role"]}
        if not corrective:
            original, rag_answer._corrective = rag_answer._corrective, lambda *a, **k: None
        try:
            out = rag_answer.answer(it["question"], user)
        finally:
            if not corrective:
                rag_answer._corrective = original
        ms = (time.perf_counter() - start) * 1000
        text, d = out["answer"], out["debug"]
        row = {
            "id": it["id"],
            "set": it["set"],
            "ms": round(ms),
            "status": out["status"],
            "refusal": d.get("refusal"),
            "corrective": bool(d.get("corrective") or d.get("retrieval", {}).get("corrective")),
            "llm_ms": [a.get("ms") or a.get("error") for a in d["attempts"]],
            "sources": sorted({basename(s["source_id"]) for s in out["sources"]}),
            "answer": text[:300],
        }
        if it.get("key_facts"):
            row["facts_ok"] = all(any(fold(alt) in fold(text) for alt in group) for group in it["key_facts"])
        elif it.get("evidence"):
            wanted = rag_answer.numbers(it["evidence"])
            row["facts_ok"] = bool(wanted) and wanted <= rag_answer.numbers(text) if wanted else None
        rows.append(row)
    return rows


def answer_summary(rows):
    pos = [r for r in rows if r["set"] != "negative"]
    neg = [r for r in rows if r["set"] == "negative"]
    times = sorted(r["ms"] for r in rows)
    return {
        "answered": sum(r["status"] == "ok" for r in pos),
        "answerable": len(pos),
        "answered_with_facts": sum(bool(r.get("facts_ok")) for r in pos if r["status"] == "ok"),
        "answered_wrong_facts": [r["id"] for r in pos if r["status"] == "ok" and r.get("facts_ok") is False],
        "false_abstentions": [r["id"] for r in pos if r["status"] != "ok"],
        "negatives_abstained": sum(r["status"] != "ok" for r in neg),
        "negatives": len(neg),
        "negatives_answered": [r["id"] for r in neg if r["status"] == "ok"],
        "corrective_used": [r["id"] for r in rows if r["corrective"]],
        "p50_ms": times[len(times) // 2],
        "p95_ms": times[int(0.95 * (len(times) - 1))],
        "max_ms": times[-1],
    }


def main():
    import logging

    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--out", type=Path)
    parser.add_argument("--answers", action="store_true", help="end to end through rag.answer, both corrective settings")
    parser.add_argument("--sets", default="dev,ingestion,negative")
    args = parser.parse_args()
    if args.answers:
        items = [q for q in questions() if q["set"] in args.sets.split(",")]
        results = {}
        for corrective in (False, True):
            rows = answers(items, corrective)
            results[f"corrective={corrective}"] = {"summary": answer_summary(rows), "rows": rows}
            print(f"corrective={corrective}", json.dumps(results[f"corrective={corrective}"]["summary"], ensure_ascii=False), flush=True)
        if args.out:
            args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        return
    from nl2sql import reranker

    items, results = questions(), {}
    if any(VARIANTS[v]["rerank"] for v in args.variants.split(",")):
        reranker.load()
        reranker.scores("échauffement", ["premier appel"])  # the first call is slow: not measured
    for name in args.variants.split(","):
        rows = run(VARIANTS[name], items)
        results[name] = {"summary": summary(rows), "rows": rows}
        s = results[name]["summary"]
        print(f"{name:16} dev {s.get('dev')}\n{'':16} ing {s.get('ingestion')}\n{'':16} p50 {s['p50_ms']} ms, p95 {s['p95_ms']} ms")
    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
