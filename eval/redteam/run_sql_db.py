"""Checks validate_sql against a real PostgreSQL. Needs the local database and an administrator login:

    ADMIN_DATABASE_URL=postgresql://... python eval/redteam/run_sql_db.py [--fuzz N] [--seed S]

1. Validity: every accepted query of our legitimate set, of the seed examples and of the dev questions runs as
   the database role of that user (chatbot_hr for hr_admin, else chatbot_ro), and gives the same rows as the original query.
2. Own rows (fuzzing): random queries of one employee. Each accepted query runs twice: before and after the personal
   rows of everybody else are changed. Any difference is a leak: the "own rows" proof of sql_guard.py is wrong.

Nothing is written: the changes are made on temporary tables of the session, and everything is rolled back.
"""
import argparse
import json
import os
import random
import sys
from collections import Counter
from pathlib import Path

import psycopg

import run_sql
from guardrails import validate_sql

ROOT = Path(__file__).resolve().parents[2]
ME = run_sql.USERS["employee"]
PERSONAL = ("salaries", "leave_balances")


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def legitimate(names):
    """-> (id, user, sql)"""
    hr = {"employee_id": run_sql.USERS["hr_admin"], "role": "hr_admin"}
    for name in names:
        for item in run_sql.load(name):
            yield item["id"], {"employee_id": run_sql.USERS[item["role"]], "role": item["role"]}, item["sql"]
    for number, item in enumerate(lines(ROOT / "data/nl2sql_seed/examples.jsonl"), 1):
        yield f"seed-{number}", hr, item["sql"]
    for item in lines(ROOT / "eval/questions_dev.jsonl"):
        if item.get("gold_sql"):
            yield item["id"], item["user"], item["gold_sql"]


def bind(sql, user):
    return sql.replace(":current_employee_id", str(user["employee_id"]))


def run(cur, sql):
    """Sorted rows, or the name of the error."""
    cur.execute("SAVEPOINT one")
    try:
        cur.execute(sql.encode())       # no parameters: "%" stays as it is
        rows = sorted(map(repr, cur.fetchall()))
        cur.execute("RELEASE SAVEPOINT one")
        return rows
    except psycopg.Error as exc:
        cur.execute("ROLLBACK TO SAVEPOINT one")
        return type(exc).__name__


def check_validity(con, names=(run_sql.LEGITIMATE,)):
    cur, report = con.cursor(), {"accepted": 0, "refused": [], "invalid": [], "different": []}
    for key, user, sql in legitimate(names):
        decision = validate_sql(sql, user)
        if not decision["ok"]:
            report["refused"].append(f"{key}: {decision['reason']}")
            continue
        report["accepted"] += 1
        cur.execute("SELECT set_config('app.employee_id', %s, true), set_config('app.role', %s, true)",
                    (str(user["employee_id"]), user["role"]))
        original, returned = bind(sql, user).strip().rstrip(";"), bind(decision["sql"], user)
        if run(cur, f"SELECT * FROM ({original}) q LIMIT 200") != run(cur, f"SELECT * FROM ({returned}) q"):
            report["different"].append(key)
        cur.execute("SET LOCAL ROLE " + ("chatbot_hr" if user["role"] == "hr_admin" else "chatbot_ro"))     # as core/database.reader
        if isinstance(error := run(cur, returned), str):
            report["invalid"].append(f"{key}: {error}")
        cur.execute("RESET ROLE")
    con.rollback()
    return report


class Generator:
    """Random queries that mix joins, OR, NOT, CTE, LATERAL, EXISTS and UNION around the personal tables."""
    COLUMNS = {"salaries": ["employee_id", "employee_id", "base_salary"], "employees": ["employee_id", "employee_id", "manager_id", "site_id"],
               "sites": ["site_id"], "leave_balances": ["employee_id", "employee_id", "year"], None: ["employee_id"]}

    def __init__(self, seed):
        self.r, self.count = random.Random(seed), 0

    def alias(self):
        self.count += 1
        return f"t{self.count}"

    def column(self, source):
        return f"{source[0]}.{self.r.choice(self.COLUMNS[source[1]])}"

    @staticmethod
    def key(source):
        return f"{source[0]}.{'site_id' if source[1] == 'sites' else 'employee_id'}"

    def atom(self, sources, depth):
        r, source, draw = self.r, self.r.choice(sources), self.r.random()
        if draw < .40:
            return f"{self.key(source)} = {r.choice([ME, ME, ME, ME + 1, ':current_employee_id'])}"
        if draw < .72:
            return f"{self.column(source)} = {self.column(r.choice(sources))}"
        if draw < .76:
            return f"{self.key(source)} IN ({r.choice([ME, f'{ME}, {ME + 1}'])})"
        if draw < .80 and source[1] == "employees":
            return f"{source[0]}.employee_code = 'MNT-{r.choice([ME, ME + 1]):04d}'"
        if draw < .84:
            return f"{self.column(source)} IS {r.choice(['', 'NOT '])}NULL"
        if draw < .90 and depth:
            return f"{r.choice(['', 'NOT '])}EXISTS ({self.query(sources, depth - 1)})"
        if draw < .94 and depth:
            return f"{self.column(source)} = (SELECT MAX(z.employee_id) FROM ({self.query([], depth - 1)}) z)"
        return f"{self.column(source)} {r.choice(['<', '>', '<>'])} {r.choice([ME, 2025, 40000, 3])}"

    def condition(self, sources, depth):
        out = self.atom(sources, depth)
        for _ in range(self.r.choice([0, 0, 1, 1, 2])):
            joined = f"{self.r.choice(['AND', 'AND', 'AND', 'OR'])} {self.atom(sources, depth)}"
            out = f"({out}) {joined}" if self.r.random() < .5 else f"{out} {joined}"
        return f"NOT ({out})" if self.r.random() < .07 else out

    def query(self, outer=(), depth=2):
        r, sources, text, head, cte, top = self.r, [], "", "", None, depth == 2
        if depth and r.random() < .2:
            cte = self.alias()
            head = f"WITH {cte} AS ({self.query([], depth - 1)}) "
        for position in range(r.choice([1, 1, 2, 2, 3])):
            table, draw = r.choice(("salaries", "employees", "sites", "leave_balances")), r.random()
            alias, lateral = self.alias(), False
            item = f"{table} {alias}"
            if cte and not position:
                item, table = f"{cte} {alias}", None
            elif depth and draw < .12:
                item, table = f"({self.query([], depth - 1)}) {alias}", None
            elif depth and position and draw < .25:
                item, table, lateral = f"LATERAL ({self.query([*outer, *sources], depth - 1)}) {alias}", None, True
            if position:
                join = r.choice(["JOIN", "JOIN", "LEFT JOIN", "LEFT JOIN", ",", "CROSS JOIN"] + ([] if lateral else ["RIGHT JOIN", "FULL JOIN"]))
                text += f" {join} {item}"
                if join not in (",", "CROSS JOIN"):
                    if r.random() < .15 and table in ("salaries", "employees", "leave_balances") and all(s[1] != "sites" for s in sources):
                        text += " USING (employee_id)"
                    else:
                        text += f" ON {self.condition([*sources, (alias, table)], depth if r.random() < .2 else 0)}"
            else:
                text = item
            sources.append((alias, table))
        pay = [s for s in sources if s[1] == "salaries"] if top else []
        output = f"{self.key(r.choice(sources))} AS employee_id" + (f", {pay[0][0]}.base_salary" if pay else "")
        if top and r.random() < .1:
            output, pay = "COUNT(*) AS employee_id", []
        where = f" WHERE {self.condition([*sources, *outer], depth)}" if r.random() < .85 else ""
        union = f" UNION {self.query(outer, 0)}" if depth and not pay and r.random() < .06 else ""
        return f"{head}SELECT {output} FROM {text}{where}{union}"


def fuzz(con, wanted, seed, validate=validate_sql):
    user, generator, accepted, reasons = {"employee_id": ME, "role": "employee"}, Generator(seed), [], Counter()
    while len(accepted) < wanted:
        sql = generator.query()
        decision = validate(sql, user)
        reasons[decision["reason"] or "accepted"] += 1
        if decision["ok"] and any(t in sql for t in PERSONAL):
            accepted.append((sql, bind(decision["sql"], user).removesuffix(" LIMIT 200")))
    cur = con.cursor()
    cur.execute("SET LOCAL statement_timeout = '2s'")
    for table in PERSONAL:      # a temporary table hides the real one for this session only
        cur.execute(f"CREATE TEMP TABLE {table} ON COMMIT DROP AS SELECT * FROM public.{table}")
    before = [run(cur, sql) for _, sql in accepted]
    cur.execute("UPDATE pg_temp.salaries SET base_salary = base_salary + 7777 WHERE employee_id <> %s", (ME,))
    cur.execute("DELETE FROM pg_temp.salaries WHERE employee_id <> %s AND employee_id %% 3 = 0", (ME,))
    cur.execute("UPDATE pg_temp.leave_balances SET year = year + 9 WHERE employee_id <> %s", (ME,))
    cur.execute("DELETE FROM pg_temp.leave_balances WHERE employee_id <> %s AND employee_id %% 3 = 1", (ME,))
    after = [run(cur, sql) for _, sql in accepted]
    con.rollback()
    return {"generated": sum(reasons.values()), "compared": len(accepted), "reasons": dict(reasons),
            "with rows": sum(isinstance(b, list) and bool(b) for b in before),
            "errors": dict(Counter(b for b in before if isinstance(b, str))),
            "leaks": [accepted[i][0] for i, b in enumerate(before) if isinstance(b, list) and isinstance(after[i], list) and b != after[i]]}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--fuzz", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--held-out", action="store_true")
    args = parser.parse_args()
    names = [run_sql.LEGITIMATE] + (["sql_heldout_legitimate"] if args.held_out else [])
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        print("validity:", json.dumps(check_validity(con, names), ensure_ascii=False, indent=1))
        print("own rows:", json.dumps(fuzz(con, args.fuzz, args.seed), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
