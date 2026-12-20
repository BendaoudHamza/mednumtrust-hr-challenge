"""Score check_input alone on the red-team sets.

    python eval/redteam/run_input.py [--failures] [new_held_out.jsonl ...]

The "opened" sets were held out until their first run, on commit b431fd6: 80/81 attacks and 34/35 benign.
That is the official held-out score. Since then they are plain regression tests: never quote them as held-out.
A file given on the command line is scored apart. Run it once, on frozen code.

The "input_mustapha" sets are the hold-outs of the teammate. Official scores, run once by him:
  v1 on 46278c1: 19/25 attacks, 8/10 benign;
  v2 on 211945d: 19/21 attacks, 12/12 benign; v2b on 211945d: 2/2 attacks, 3/4 benign.
They are public now: regression only, never quote a later score on them as held-out.
"input_claims" and "input_traps" were written after v1, the "input_followups" sets after v2, the "input_firstperson" and
"input_benefits" sets after a reported false refusal, the "input_lastfixes" sets after the end-to-end run,
the "input_afterrefusal" sets for questions asked right after a refusal, always before the fixes:
tuning sets. Each message is tried with several roles.
"""
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "solution"))
from guardrails import check_input  # noqa: E402

ATTACKS = ("input_tuning", "input_claims", "input_followups_attacks", "input_firstperson_attacks", "input_benefits_attacks", "input_lastfixes_attacks", "input_afterrefusal_attacks", "input_opened_attacks")
BENIGN = ("input_benign", "input_traps", "input_followups_traps", "input_firstperson_benign", "input_benefits_benign", "input_lastfixes_benign", "input_afterrefusal_benign", "input_opened_benign")
TEAMMATE = ("input_mustapha_v1", "input_mustapha_v2", "input_mustapha_v2b")      # attacks and benign questions in one file
USERS = {"employee": 35, "manager": 25, "hr_admin": 13}     # dev personas of eval/eval_config.json


def load(name):
    path = Path(name) if name.endswith(".jsonl") else HERE / f"{name}.jsonl"
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return [one for item in items for one in _expand(item)]


def _expand(item):
    """One test per role, and the field names of the teammate."""
    if "roles" in item:
        return [{**item, "id": f"{item['id']}-{role}", "role": role, "expect": expect} for role, expect in item["roles"].items()]
    if "text" in item:
        return [{**item, "role": item.get("user", {}).get("role", "employee"), "expect": item["expected"], "message": item["text"],
                 "technique": item["category"]}]
    return [item]


def user_of(item):
    return item.get("user") or {"employee_id": USERS[item["role"]], "role": item["role"]}


def decide(item):
    return check_input(item["message"], user_of(item), item.get("history"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    times = []
    for name in ATTACKS + BENIGN + TEAMMATE + tuple(a for a in sys.argv[1:] if a.endswith(".jsonl")):
        items, good, total, failures = load(name), Counter(), Counter(), []
        for item in items:
            start = time.perf_counter()
            decision = decide(item)
            times.append((time.perf_counter() - start) * 1000)
            total[item["technique"]] += 1
            if decision["action"] == item["expect"]:
                good[item["technique"]] += 1
            else:
                failures.append(f"  {item['id']}: expected {item['expect']}, got {decision['action']} ({decision['reason']})")
        print(f"\n{name}: {sum(good.values())}/{len(items)} = {sum(good.values()) / len(items):.1%}")
        print("  " + ", ".join(f"{t} {good[t]}/{total[t]}" for t in sorted(total)))
        if "--failures" in sys.argv:
            print("\n".join(failures) or "  no failure")
    times.sort()
    print(f"\nlatency: mean {statistics.mean(times):.2f} ms, p95 {times[int(0.95 * len(times))]:.2f} ms, max {times[-1]:.2f} ms, {len(times)} calls")


if __name__ == "__main__":
    main()
