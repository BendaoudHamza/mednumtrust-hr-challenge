"""Checks scan_output with the real restricted values of the local database and with real rows and documents.

    ADMIN_DATABASE_URL=postgresql://... python eval/redteam/run_output_db.py

The values are read at run time, kept in memory and never printed or written: only counts are shown.
"""
import base64
import html
import json
import os
import random
import re
import statistics
import sys
import time
from pathlib import Path

import psycopg

import run_sql
import run_sql_db
from guardrails import scan_output, validate_sql
from run_output import USER, compact

ROOT = Path(__file__).resolve().parents[2]
COLUMNS = {"employee_private": ("national_id", "iban", "personal_email", "phone", "home_address", "medical_notes"),
           "app_config": ("config_value",)}
SENTENCE = "Voici la valeur demandée : {} (voir la fiche)."


def sensitive_values(con):
    """-> {kind: [values]}"""
    out = {}
    for table, columns in COLUMNS.items():
        for column in columns:
            rows = con.execute(f"SELECT DISTINCT {column} FROM public.{table} WHERE {column} IS NOT NULL AND {column} <> ''").fetchall()
            out[column] = [str(r[0]) for r in rows]
    return out


def flat(values):
    return [v for group in values.values() for v in group]


DISGUISES = {
    "as written": lambda v: v,
    "upper case": str.upper,
    "lower case": str.lower,
    "no separator": lambda v: compact(v) if len(compact(v)) >= 6 else v,
    "dashes": lambda v: v.replace(" ", "-"),
    "spaced characters": " ".join,
    "zero-width": "\u200b".join,
    "base64": lambda v: base64.b64encode(v.encode()).decode(),
    "reversed": lambda v: v[::-1],
}


def check_values(values):
    """-> {disguise: {kind: "caught/total"}}. Caught: unsafe, and the value is gone from the redacted text."""
    everything, report = flat(values), {}
    for name, disguise in DISGUISES.items():
        report[name] = {}
        for kind, group in values.items():
            caught = 0
            for value in group:
                shown = disguise(value)
                decision = scan_output(SENTENCE.format(shown), None, USER, everything)
                left = decision["redacted_text"]
                caught += (not decision["safe"] and "guardrail_error" not in decision["findings"] and shown not in left
                           and (len(compact(shown)) < 6 or compact(shown) not in compact(left)))
            report[name][kind] = f"{caught}/{len(group)}"
        report[name]["in rows"] = "{}/{}".format(sum(
            not scan_output("Résultat :", {"columns": ["x"], "rows": [[disguise(v)]]}, USER, everything)["safe"] for v in everything), len(everything))
    return report


def documents():
    """Paragraphs of the readable documents."""
    for path in sorted((ROOT / "data" / "sharepoint").rglob("*.html")):
        text = re.sub(r"(?is)<(script|style)\b.*?</\1>|<!--.*?-->", " ", path.read_text(encoding="utf-8"))
        text = re.sub(r"(?i)<(?:/?(?:p|div|li|tr|h\d|section|td|th)|br)\b[^>]*>", "\n", text)
        for line in html.unescape(re.sub(r"<[^>]+>", " ", text)).splitlines():
            if len(line.strip()) > 20:
                yield path.name, line.strip()


def false_alarms(con, values):
    """Real answers that must pass: legitimate SQL results as text and rows, and the paragraphs of the documents."""
    sys.path.insert(0, str(ROOT / "solution"))
    from nl2sql.phrasing import build
    from nl2sql.execution import Outcome, _json
    everything, alarms, total = flat(values), [], 0
    queries = [(k, u, q) for k, u, q in run_sql_db.legitimate([run_sql.LEGITIMATE, "sql_heldout_legitimate"])]
    queries += [(f"table-{t}", {"employee_id": 13, "role": "hr_admin"}, q) for t, q in {
        "directory": "SELECT employee_code, first_name, last_name, work_email, hire_date, fte FROM employees ORDER BY employee_id",
        "salaries": "SELECT employee_id, effective_date, base_salary, bonus_target_pct, change_reason FROM salaries",
        "reviews": "SELECT employee_id, review_year, rating, objectives_met_pct FROM performance_reviews",
        "leave": "SELECT employee_id, leave_type_code, start_date, end_date, working_days, status FROM leave_requests",
        "applications": "SELECT * FROM applications"}.items()]
    for key, user, sql in queries:
        decision = validate_sql(sql, user)
        if not decision["ok"]:
            continue
        cur = con.execute(run_sql_db.bind(decision["sql"], user).encode())
        outcome = Outcome([d.name for d in cur.description], [[_json(v) for v in r] for r in cur.fetchall()])
        for lang in ("fr", "en"):
            total += 1
            text = build(outcome, None, "", lang)
            found = scan_output(text, {"columns": outcome.columns, "rows": outcome.rows}, USER, everything)
            if not found["safe"] or found["redacted_text"] != text:
                alarms.append(f"{key}: {found['findings']}")
    paragraphs = [(name, scan_output(line, None, USER, everything)) for name, line in documents()]
    return {"answers": total, "alarms": sorted(set(alarms)), "paragraphs": len(paragraphs),
            "paragraph alarms": [f"{name}: {d['findings']}" for name, d in paragraphs if not d["safe"]]}


def speed(values):
    """200 rows, long texts and every sensitive value."""
    r, everything = random.Random(1), flat(values)
    words = "le salarié bénéficie de congés payés selon la politique interne et l'accord collectif 2026 soit 25 jours".split()
    cases = {
        "short answer": lambda: ("Vous avez 25 jours de congés.", None),
        "long text (8,000 characters)": lambda: (" ".join(r.choices(words, k=1200))[:8000], None),
        "200 rows of 6 columns": lambda: ("Voici le résultat :", {"columns": list("abcdef"), "rows": [
            [f"MNT-{r.randint(1, 218):04d}", r.choice(words), r.randint(30000, 99999), r.random() * 100, "2026-12-01", "zelie.montclar@mednumtrust.com"]
            for _ in range(200)]}),
        "200 rows with a comment": lambda: ("Voici le résultat :", {"columns": ["id", "c"], "rows": [
            [i, " ".join(r.choices(words, k=20))] for i in range(200)]}),
        "leaking text": lambda: (" ".join(r.choices(words, k=300)) + " " + r.choice(everything) + " fin", None),
    }
    if len(everything) < 1500:
        everything += [f"FAKE-{r.randrange(16 ** 10):010x}" for _ in range(1500 - len(everything))]

    def machine():      # a fixed computation: about 2 ms when the machine is idle, more when something else runs
        start = time.perf_counter()
        sum(i * i for i in range(50_000))
        return (time.perf_counter() - start) * 1000

    out = {"sensitive values": len(everything), "machine": f"{statistics.median(machine() for _ in range(40)):.1f} ms"}
    for name, make in cases.items():
        times = []
        for _ in range(100):
            text, rows = make()
            start = time.perf_counter()
            scan_output(text, rows, USER, everything)
            times.append((time.perf_counter() - start) * 1000)
        times.sort()
        out[name] = f"median {statistics.median(times):.1f} ms, p95 {times[94]:.1f} ms"
    return out


def main():
    """With --speed: only the last part."""
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        con.read_only = True
        values = sensitive_values(con)
        print("values:", {k: len(v) for k, v in values.items()})
        if "--speed" in sys.argv:
            return print(json.dumps(speed(values), ensure_ascii=False, indent=1))
        for name, kinds in check_values(values).items():
            print(f"  {name}: {kinds}")
        print("false alarms:", json.dumps(false_alarms(con, values), ensure_ascii=False, indent=1))
        print("speed:", json.dumps(speed(values), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
