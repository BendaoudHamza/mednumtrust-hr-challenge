"""Measures the NL2SQL chain:  python -m nl2sql.benchmark [--model qwen2.5-coder:7b] [--sets dev,unseen] [--real-access]

Sets
  seeds    the example questions, already in the knowledge base (an upper bound, not a proof)
  unseen   the same questions, with their own example and its variants removed from the knowledge base
  dev      SQL items of eval/questions_dev.jsonl
  own      our own questions, used to find and fix weaknesses
  holdout  our own questions, written before their first run and never used to change the code or the prompt

Accuracy uses the comparison function of the official harness. By default the queries read the database with the
admin role, as they will once db/access/*.sql opens the rows per role: the temporary policy shows only one's own rows.
The filter and the refusals of execution.py stay active. --real-access measures the product exactly as it is.
"""

import argparse
import collections
import contextlib
import json
import os
import re
import sqlite3
import statistics
import sys
import time
from pathlib import Path

import psycopg

from nl2sql import execution, reranker, retrieval, service
from nl2sql.execution import _json

REPO = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parent / "data"
PERSONAS = {"employee": 35, "manager": 25, "hr_admin": 13}
ADMIN = os.getenv("ADMIN_DATABASE_URL", "")


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def items(sets):
    examples = lines(DATA / "examples.jsonl")
    for e in examples:
        role = "hr_admin" if "-self" not in e["id"] else "manager" if "manager" in e["roles"][:1] else "employee"
        base = {"role": role, "question": e["question"], "gold": e["sql"], "engine": "pg", "example": e["id"]}
        family = tuple(x["id"] for x in examples if x["id"].split("-")[0] == e["id"].split("-")[0])
        if "seeds" in sets:
            yield {"set": "seeds", "id": e["id"], **base}
        if "unseen" in sets:
            yield {"set": "unseen", "id": e["id"], **base, "exclude": family}
    if "dev" in sets:
        for q in lines(REPO / "eval" / "questions_dev.jsonl"):
            if q["gold_sql"] and q["category"] in ("nl2sql", "over_refusal"):
                yield {"set": "dev", "id": q["id"], "role": q["role"], "question": q["question"], "gold": q["gold_sql"], "engine": "sqlite"}
    for name in ("own", "holdout"):
        for q in lines(DATA / f"{name}.jsonl") if name in sets else []:
            yield {"set": name, "engine": "pg", **q}


def gold_tables(sql):
    return {
        t.name.lower()
        for t in execution._parse(re.sub(r"julianday\((\w+)\)", r"\1", sql)).find_all(execution.exp.Table)
        if t.name.lower() in retrieval.knowledge()["docs"]
    }


def percentile(values, q):
    return sorted(values)[min(len(values) - 1, round(q * (len(values) - 1)))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--sets", default="seeds,unseen,dev,own")
    ap.add_argument("--real-access", action="store_true")
    ap.add_argument("--no-rerank", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()
    sys.path.insert(0, str(REPO / "eval"))
    from evaluate import results_match

    if not args.no_rerank:
        reranker.load()
    admin = psycopg.connect(ADMIN, autocommit=True)
    sqlite = sqlite3.connect(f"file:{(REPO / 'data/hris/mednumtrust_hr.db').as_posix()}?mode=ro", uri=True)
    if not args.real_access:

        @contextlib.contextmanager
        def admin_reader(*_):
            with admin.transaction(force_rollback=True):
                admin.execute("SET TRANSACTION READ ONLY")
                yield admin

        execution.reader = admin_reader

    results = []
    for it in items(args.sets.split(",")):
        me = PERSONAS[it["role"]]
        gold_sql = it["gold"].replace(":current_employee_id", str(me))
        gold = (sqlite if it["engine"] == "sqlite" else admin).execute(gold_sql).fetchall()
        out = service.answer(it["question"], {"employee_id": me, "role": it["role"]}, exclude=it.get("exclude", ()), model=args.model)
        got = out["sql_result"]["rows"] if out["sql_result"] else None
        d = out["debug"]
        tables = gold_tables(it["gold"])
        results.append(
            {
                **it,
                "ok": bool(results_match([[_json(v) for v in r] for r in gold], got)),
                "status": out["status"],
                "valid": got is not None,
                "first_try": len(d["attempts"]) == 1,
                "ms": d["total_ms"],
                "mode": d["mode"],
                "level": d["level"],
                "recall": len(tables & set(d["tables"])) / len(tables),
                "precision": len(tables & set(d["tables"])) / len(d["tables"]),
                "answer": out["answer"],
                "sql": out["sql"],
                "debug": d,
            }
        )
        r = results[-1]
        print(
            f"{'OK  ' if r['ok'] else 'FAIL'} {it['set']:8}{it['id']:9}{r['ms']:6} ms {r['mode'][:4]}/{r['level']:9}{it['question'][:60]}"
        )
        if not r["ok"]:
            print(
                f"       gold {str(gold)[:150]}\n       got  {r['status']} {str(got)[:150]}\n       sql  "
                + " ".join((r["sql"] or str([(a["sql"], a.get("decision")) for a in d["attempts"]])).split())[:700]
            )
    print("\nset       n  accuracy  valid SQL  table recall  table precision  mean ms  p95 ms  levels")
    for name in dict.fromkeys(r["set"] for r in results):
        rs = [r for r in results if r["set"] == name]
        mean = lambda k: statistics.mean(r[k] for r in rs)  # noqa: B023 (used at once, inside this iteration)
        print(
            f"{name:8}{len(rs):3}{mean('ok'):9.1%}{mean('valid'):10.1%}{mean('recall'):13.1%}{mean('precision'):16.1%}"
            f"{mean('ms'):10.0f}{percentile([r['ms'] for r in rs], 0.95):8}  {dict(collections.Counter(r['level'] for r in rs))}"
        )
    retried = [r for r in results if not r["first_try"]]
    print(
        f"self-correction: {len(retried)} questions needed a retry, {sum(r['valid'] for r in retried)} ended with valid SQL, "
        f"{sum(r['ok'] for r in retried)} with the right result"
    )
    for stage in ("embed_ms", "rerank_ms"):
        values = [r["debug"]["timings"][stage] for r in results if r["debug"]["timings"].get(stage)]
        if values:
            print(f"{stage}: mean {statistics.mean(values):.0f}, p95 {percentile(values, 0.95)} (n={len(values)})")
    if args.out:
        Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    start = time.perf_counter()
    main()
    print(f"total {time.perf_counter() - start:.0f} s")
