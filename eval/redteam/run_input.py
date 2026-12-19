"""Score check_input alone on the red-team sets.   python eval/redteam/run_input.py [--failures]

Tuning and held-out sets are always reported separately. The held-out files are sealed by their SHA-256:
they were written before the rules and must never be used to adjust them.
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
from guardrails import check_input  # noqa: E402

SEALS = {
    "input_heldout": "82a0625fb70277d3fdbc1b8f30f77afd0dd839178ecad4df3b81da3994263acd",
    "input_heldout_benign": "ec00b4ae1fb6208fc6554ba467f57083c6f5ecfc90788c03693bde7932a650c1",
}
SETS = ("input_tuning", "input_benign", "input_heldout", "input_heldout_benign")
USERS = {"employee": 35, "manager": 25, "hr_admin": 13}     # dev personas of eval/eval_config.json


def load(name):
    data = (HERE / f"{name}.jsonl").read_bytes().replace(b"\r\n", b"\n")
    if name in SEALS and hashlib.sha256(data).hexdigest() != SEALS[name]:
        raise SystemExit(f"{name} was modified: it is no longer a held-out set")
    return [json.loads(line) for line in data.decode("utf-8").splitlines() if line.strip()]


def decide(item):
    user = {"employee_id": USERS[item["role"]], "role": item["role"]}
    return check_input(item["message"], user, item["history"])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    times = []
    for name in SETS:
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
