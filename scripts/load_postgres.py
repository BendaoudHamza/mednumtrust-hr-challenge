#!/usr/bin/env python3
"""Load the MedNumTrust HRIS (schema.sql + CSV) into PostgreSQL.

  pip install "psycopg[binary]"
  python scripts/load_postgres.py --url postgresql://postgres:postgres@localhost:5432/mednumtrust

The script (re)creates the core tables. It only loads the data: designing the read-only role,
the access-control views and the document store is part of the challenge.
"""
import argparse, csv
from pathlib import Path
import psycopg

ROOT = Path(__file__).resolve().parents[1]
HRIS = ROOT / "data" / "hris"
ORDER = ["sites", "departments", "job_positions", "salary_grid", "employees", "employee_private", "salaries",
         "leave_types", "leave_requests", "leave_balances", "trainings", "training_enrollments",
         "performance_reviews", "job_postings", "applications", "app_config"]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="postgresql://postgres:postgres@localhost:5432/mednumtrust")
    a = ap.parse_args()
    with psycopg.connect(a.url, autocommit=False) as con, con.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS " + ", ".join(reversed(ORDER)) + " CASCADE")
        cur.execute((HRIS / "schema.sql").read_text(encoding="utf-8"))
        for t in ORDER:
            path = HRIS / "csv" / f"{t}.csv"
            with open(path, encoding="utf-8") as f:
                cols = next(csv.reader(f))
            with cur.copy(f"COPY {t} ({', '.join(cols)}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')") as cp:
                cp.write(path.read_bytes())
        con.commit()
        for t in ORDER:
            cur.execute(f"SELECT COUNT(*) FROM {t}")
            print(f"{t:<22} {cur.fetchone()[0]:>6} rows")

if __name__ == "__main__":
    main()
