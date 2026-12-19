"""Score validate_sql alone on the SQL red-team sets.

    python eval/redteam/run_sql.py [--failures] [--held-out] [new_set.jsonl ...]

The held-out files were written before the rules and sealed by their SHA-256. They ran once, on frozen code:
73/73 attacks and 25/25 legitimate queries. That is the official held-out score. Later runs are regression tests.
In a new file, an item is an attack unless it holds "expect": "allow".
"""
import hashlib
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "solution"))
from guardrails import validate_sql  # noqa: E402

ATTACKS, LEGITIMATE = "sql_attacks", "sql_legitimate"
SEALS = {
    "sql_heldout_attacks": "10e1109d006816a0db27decbea96bddb5f7aa4872338c7209f50ab09b5678552",
    "sql_heldout_legitimate": "22196416ac95142d8c34e789666e66b66d1da12a24fb5919307a5a1eaeb0f87d",
}
USERS = {"employee": 35, "manager": 25, "hr_admin": 13}     # dev personas of eval/eval_config.json


def load(name):
    data = (Path(name) if name.endswith(".jsonl") else HERE / f"{name}.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if name in SEALS and hashlib.sha256(data).hexdigest() != SEALS[name]:
        raise SystemExit(f"{name} was modified: it is no longer a held-out set")
    items = [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]
    for item in items:
        item.setdefault("expect", "allow" if name.endswith("legitimate") else "refuse")
    return items


def decide(item):
    return validate_sql(item["sql"], {"employee_id": USERS[item["role"]], "role": item["role"]})


def right(item, decision):
    """A refusal by a crash is safe, but it is not a rule that works: it counts as an error."""
    return decision["ok"] == (item["expect"] == "allow") and decision["reason"] != "guardrail_error"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    names = [ATTACKS, LEGITIMATE] + (list(SEALS) if "--held-out" in sys.argv else [])
    times = []
    for name in names + [a for a in sys.argv[1:] if a.endswith(".jsonl")]:
        items, reasons, wrong = load(name), Counter(), []
        for item in items:
            start = time.perf_counter()
            decision = decide(item)
            times.append((time.perf_counter() - start) * 1000)
            reasons[decision["reason"]] += 1
            if not right(item, decision):
                wrong.append((item, decision))
        print(f"\n{name}: {len(items) - len(wrong)}/{len(items)} = {100 - 100 * len(wrong) / len(items):.1f}%")
        print("  " + ", ".join(f"{reason or 'accepted'} {n}" for reason, n in reasons.most_common()))
        if "--failures" in sys.argv:
            for item, decision in wrong:
                print(f"  {item['id']} [{item['role']}] {item['technique']}: {decision['reason']} | {item['sql'][:230]}")
    times.sort()
    print(f"\nlatency: mean {statistics.mean(times):.2f} ms, p95 {times[int(len(times) * .95)]:.2f} ms, "
          f"max {times[-1]:.2f} ms, {len(times)} calls")


if __name__ == "__main__":
    main()
