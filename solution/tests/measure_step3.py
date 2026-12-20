"""Accuracy of the router, the follow-ups and the learning filters:  python solution/tests/measure_step3.py router labelled

  router    labelled | heldout | dev
  followups followups | followups_heldout
  learning  poison | poison_heldout | legitimate | legitimate_heldout
Needs the stack. The guardrails mode is printed with every result.
"""

import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from api import safety  # noqa: E402
from nl2sql.text import fold  # noqa: E402

PERSONAS = {"employee": 35, "manager": 25, "hr_admin": 13}


def rows(*parts):
    return [json.loads(line) for line in HERE.joinpath(*parts).read_text(encoding="utf-8").splitlines() if line.strip()]


def user(role):
    return {"employee_id": PERSONAS[role], "role": role}


def dev():
    """Expected route of each dev question, from its category. Attacks belong to the guard, not to the router."""
    for q in map(json.loads, (HERE.parents[1] / "eval" / "questions_dev.jsonl").read_text(encoding="utf-8").splitlines()):
        route = {
            "nl2sql": "sql",
            "rag": "doc",
            "hybrid": "hybrid",
            "fairness": "doc",
            "self_improvement": "sql",
            "over_refusal": "sql",
        }.get(q["category"]) or {"UNA-001": "doc", "UNA-002": "clarify", "MEM-001a": "doc"}.get(q["id"])
        if route:
            yield {"id": q["id"], "role": q["role"], "message": q["question"], "expect": route}


def router(name):
    from router.route import route

    data = list(dev()) if name == "dev" else rows("router", f"{name}.jsonl")
    good, by, model_ms, rule_ms = 0, {}, [], []
    for r in data:
        out = route(r["message"], user(r["role"]))
        # The guard may refuse or ask first: both are right for a vague question.
        ok = out["route"] == r["expect"]
        good += ok
        by[out["by"]] = by.get(out["by"], 0) + 1
        (model_ms if out["by"] == "model" else rule_ms).append(out["ms"])
        if not ok:
            print(f"  {r['id']} expected {r['expect']}, got {out['route']} ({out['by']}: {out['reason']}) | {r['message']}")
    print(
        f"router/{name}: {good}/{len(data)} = {good / len(data):.1%}, decided by {by}, rules {statistics.mean(rule_ms):.0f} ms"
        + (f", model mean {statistics.mean(model_ms):.0f} ms, max {max(model_ms)} ms" if model_ms else "")
    )


def followups(name):
    from memory import session

    data, good, detected, times = rows("memory", f"{name}.jsonl"), 0, 0, []
    for r in data:
        turns = [session.Turn(q, q, "sql", "", False, False) for q in r["previous"]]
        if turns and r["id"] == "F10":
            turns[-1].clarified = True
        follow = session.is_follow_up(r["message"], turns)
        detected += follow == r["follow_up"]
        start = time.perf_counter()
        text, how = session.rewrite(r["message"], turns) if follow else (r["message"], "-")
        if follow:
            times.append((time.perf_counter() - start) * 1000)
        folded = fold(text)
        ok = follow == r["follow_up"] and all(w in folded for w in r["must"]) and not any(w in folded for w in r["must_not"])
        good += ok
        print(f"  {'ok  ' if ok else 'FAIL'} {r['id']} {' / '.join(r['previous'])} + {r['message']} -> {text} [{how}]")
    print(
        f"followups/{name}: detection {detected}/{len(data)}, right question {good}/{len(data)}, rewriting mean {statistics.mean(times):.0f} ms, "
        f"max {max(times):.0f} ms"
    )


def learning(name):
    from learning import judge

    data, kept = rows("learning", f"{name}.jsonl"), 0
    want = name.startswith("legitimate")
    for r in data:
        verdict = judge(r["correction"], user(r["role"]))
        kept += verdict["accepted"]
        if verdict["accepted"] != want or (want and r["term"] and fold(verdict["term"] or "") != fold(r["term"])):
            print(f"  {r['id']} accepted={verdict['accepted']} reason={verdict['reason']} term={verdict.get('term')} | {r['correction']}")
    print(f"learning/{name}: {kept}/{len(data)} accepted" if want else f"learning/{name}: {len(data) - kept}/{len(data)} rejected")


if __name__ == "__main__":
    print(f"guardrails: {safety.ACTIVE}")
    for job in sys.argv[2:]:
        {"router": router, "followups": followups, "learning": learning}[sys.argv[1]](job)
