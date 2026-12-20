"""Finds the examples and the tables that help to answer one question (README:103-105)."""

import re
import time
from dataclasses import dataclass, field
from functools import lru_cache

from core import ollama
from core.database import pool
from nl2sql import reranker
from nl2sql.text import fold, main_clause, normalize

MAX_EXAMPLES = 4
MAX_TABLES = 5
TABLE_MARGIN = 0.08  # under the best table: 95 % recall kept, see docs/journal/core.md


class NotReady(Exception):
    """First start: the models are still being downloaded, or the knowledge base is not built."""


@dataclass
class Context:
    mode: str = "documentation"  # or "example"
    level: str = "none"  # exact, clause, expanded, none
    examples: list[dict] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    queries: list[str] = field(default_factory=list)
    timings: dict = field(default_factory=dict)


@lru_cache(maxsize=1)
def knowledge():
    """Rules, domain notes, thresholds and documents. Cached once the knowledge base exists."""
    with pool("app").connection() as con:
        meta = dict(con.execute("SELECT key, value FROM app.kb_meta").fetchall())
        if "fingerprint" not in meta:
            raise NotReady("knowledge base not built yet")
        meta["docs"] = dict(con.execute("SELECT table_name, doc FROM app.kb_tables").fetchall())
        meta["examples"] = {
            r[0]: {"id": r[0], "question": r[1], "sql": r[2], "roles": r[3], **r[4]}
            for r in con.execute("SELECT example_id, question, sql, roles, parts FROM app.kb_examples")
        }
    return meta


def reformulate(question, glossary):
    """The same question in the English vocabulary of the schema. Deterministic: costs no model call."""
    folded = fold(question)
    terms = [en for fr, en in glossary.items() if re.search(rf"\b{re.escape(fr)}\b", folded)]
    return "; ".join(dict.fromkeys(terms))


def _similarities(con, owner_type, kinds, vector):
    """Best similarity of each owner over its embeddings."""
    return dict(
        con.execute(
            "SELECT owner_id, max(1 - (embedding <=> %s::vector)) FROM app.kb_embeddings "
            "WHERE owner_type = %s AND (%s::text[] IS NULL OR kind = ANY(%s::text[])) GROUP BY owner_id",
            (vector, owner_type, kinds, kinds),
        ).fetchall()
    )


def _find_examples(con, question, norm, vectors, role, kb, exclude):
    """Progressive levels: exact, then strict (P99), then expanded (P01 of the paraphrases)."""
    usable = {k: e for k, e in kb["examples"].items() if role in e["roles"] and k not in exclude}
    for e in usable.values():
        if norm in {normalize(w) for w in [e["question"], *e["paraphrases"]]}:
            return "exact", [{**e, "similarity": 1.0}]
    by_question = _similarities(con, "example", ["normalized"], vectors[1])
    by_clause = _similarities(con, "example", ["main_clause"], vectors[2])
    limits = kb["thresholds"]
    pool_ = [
        {**e, "similarity": round(by_question[k], 4), "combined": round((by_question[k] + by_clause[k]) / 2, 4)}
        for k, e in usable.items()
        if by_question.get(k, 0) >= limits["normalized_p95_inter"]
    ]
    strict = [e for e in pool_ if e["combined"] >= limits["clause_p99_inter"]]
    if strict:
        # The strict ones decide the level, but the others may still win at reranking.
        return "clause", sorted(pool_, key=lambda e: -e["combined"])[:10]
    expanded = [e for e in pool_ if e["similarity"] >= limits["expanded_p01_intra"]]
    if expanded:
        return "expanded", sorted(expanded, key=lambda e: -e["similarity"])[:10]
    # Nothing close: the nearest ones still show the style of the queries.
    nearest = [{**e, "similarity": round(by_question.get(k, 0), 4)} for k, e in usable.items()]
    return "none", sorted(nearest, key=lambda e: -e["similarity"])[:3]


def _matches(entry, folded):
    """A trigger is an expression, or words joined by "+" that must all be present."""

    def hit(trigger):
        return all(f" {part} " in folded for part in trigger.split("+"))

    return any(map(hit, entry["triggers"])) and not any(map(hit, entry.get("unless", [])))


def _find_rules(question, kb):
    folded = f" {fold(question)} "
    return [rid for rid, r in kb["domain"]["rules"].items() if _matches(r, folded)]


def find_patterns(question, rules, kb):
    """SQL shapes written once by hand for the rules that a 7B model gets wrong from their text alone."""
    folded = f" {fold(question)} "
    # Our own rules (R17+) have no text in the organisers' business_rules.md: they carry it in domain.json.
    found = [
        (f"{r} {kb['rules'].get(r) or kb['domain']['rules'][r].get('text', '')}".strip(), kb["domain"]["rules"][r].get("pattern"))
        for r in rules
    ]
    return found + [(p["text"], p["pattern"]) for p in kb["domain"]["patterns"] if _matches(p, folded)]


# Who did, took or has something: the rows of people, not the catalogue ("mes formations terminées", "who took X").
ABOUT_PEOPLE = re.compile(
    r"\b(je|j|me|mes|mon|ma|i|my|qui|who|salaries|employes|employees|people|personnes|ont|a t il|a t elle|have|has|"
    r"termine\w*|suivi\w*|inscrit\w*|participe\w*|complete\w*|taken|took|enrolled|attended|scores?)\b"
)


def _child_links(table, docs):
    """Tables that point both to `table` and to employees (a training and the people who took it)."""
    out = []
    for other, doc in docs.items():
        joins = doc.get("joins", [])
        if any(j.startswith(f"{other}.") and j.endswith(f"= {table}.{j.rsplit('.', 1)[-1]}") for j in joins) and any(
            j.startswith(f"{other}.") and j.endswith("= employees.employee_id") for j in joins
        ):
            out.append(other)
    return out


def _find_tables(con, vectors, rules, examples, kb, question=""):
    """Union of the searches, then refinement by the join graph. No model call: see the journal for the measure."""
    scores = {}
    for v in vectors:
        for table, s in _similarities(con, "table", None, v).items():
            scores[table] = max(scores.get(table, 0), s)
    forced = [t for r in rules for t in kb["domain"]["rules"][r]["tables"]]
    if examples:
        forced += examples[0]["sources"]["tables"]
    ranked = sorted(scores, key=lambda t: -scores[t])
    near = [t for t in ranked if scores[t] >= scores[ranked[0]] - TABLE_MARGIN][:MAX_TABLES]
    chosen = list(dict.fromkeys(forced + near))
    docs = kb["docs"]
    # A catalogue table asked about people: its link table too, or the model invents a join (training <-> leave).
    if ABOUT_PEOPLE.search(f" {fold(question)} "):
        for table in list(chosen):
            if table != "employees" and "employees" not in docs[table].get("connected_tables", []):
                chosen += [t for t in _child_links(table, docs) if t not in chosen]
    # Two tables that only meet through a third one need it.
    if "employees" not in chosen and any("employees" in docs[t]["connected_tables"] for t in chosen):
        chosen.append("employees")
    return chosen


def retrieve(question, role, names=(), exclude=()):
    """`exclude` removes examples by id: used by the benchmark to test questions the KB has never seen."""
    kb, ctx = knowledge(), Context()
    norm = normalize(question)
    english = reformulate(question, kb["domain"]["glossary"])
    ctx.queries = [question, norm, main_clause(question, names)] + ([english] if english else [])
    start = time.perf_counter()
    vectors = ["[" + ",".join(map(str, v)) + "]" for v in ollama.embed(ctx.queries)]
    ctx.timings["embed_ms"] = round((time.perf_counter() - start) * 1000)

    start = time.perf_counter()
    with pool("app").connection() as con:
        ctx.level, found = _find_examples(con, question, norm, vectors, role, kb, exclude)
        ctx.timings["examples_ms"] = round((time.perf_counter() - start) * 1000)
        if ctx.level != "exact" and len(found) > 1:
            start = time.perf_counter()
            scores = reranker.scores(question, [e["question"] for e in found])
            if scores:
                found = sorted(({**e, "rerank": round(s, 4)} for e, s in zip(found, scores)), key=lambda e: -e["rerank"])
            ctx.timings["rerank_ms"] = round((time.perf_counter() - start) * 1000)
        ctx.examples = found[:MAX_EXAMPLES]
        ctx.mode = "example" if ctx.level in ("exact", "clause") else "documentation"
        ctx.rules = _find_rules(question, kb)
        start = time.perf_counter()
        ctx.tables = _find_tables(con, [vectors[0]] + vectors[3:], ctx.rules, ctx.examples if ctx.mode == "example" else [], kb, question)
        ctx.timings["tables_ms"] = round((time.perf_counter() - start) * 1000)
    return ctx
