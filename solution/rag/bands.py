"""Band tables read by the code, never by the model.

A rule given as bands ("moins de 5 ans: 0 / 5 ans à moins de 10 ans: 1 jour / 15 ans et plus: 3 jours") is applied to a
value computed from the database (the person's seniority). The model misreads such tables: it took 7 years for the
"15 and more" row. So the code parses the first column of the structured table into intervals, picks the row that
holds the value, and the answer must give that row's value (checked in rag/answer.py).

Only tables whose every row parses, in years, with intervals that do not overlap, are used: anything else is left
to the usual answer.
"""

import math
import re

from core.database import pool
from nl2sql.text import fold

_N = r"(\d+(?:[.,]\d+)?)"
_UNIT = r"\s*(?:ans?|annees?|years?)?"
# (pattern, interval from the numbers found), tried in order on the folded label.
SHAPES = [
    (re.compile(rf"^(?:de\s*)?{_N}{_UNIT}\s*(?:a|to|-)\s*moins de\s*{_N}"), lambda a, b: (a, b)),
    (re.compile(rf"^(?:from\s*)?{_N}{_UNIT}\s*to less than\s*{_N}"), lambda a, b: (a, b)),
    (re.compile(rf"^(?:moins de|less than|under|fewer than|<)\s*{_N}"), lambda a: (-math.inf, a)),
    (re.compile(rf"^(?:jusqu a|up to|<=)\s*{_N}"), lambda a: (-math.inf, a + 1)),
    (re.compile(rf"^{_N}{_UNIT}\s*(?:et plus|ou plus|and (?:more|over)|or more|\+)"), lambda a: (a, math.inf)),
    (re.compile(rf"^(?:au moins|at least|a partir de|from|>=)\s*{_N}"), lambda a: (a, math.inf)),
    (re.compile(rf"^(?:plus de|more than|over|>)\s*{_N}"), lambda a: (a + 1e-9, math.inf)),
    (re.compile(rf"^(?:de\s*|between\s*)?{_N}{_UNIT}\s*(?:a|to|-|et|and)\s*{_N}"), lambda a, b: (a, b + 1)),
]
YEARS = re.compile(r"\b(ans?|annees?|years?|anciennete|seniority|age)\b")
# The rule counts seniority at the 1st of January: then that value, else today's.
JANUARY = re.compile(r"\b(1er janvier|1 janvier|premier janvier|january 1|1st of january|1 january)\b")


def interval(label):
    text = fold(str(label)).replace(",", ".")
    for shape, make in SHAPES:
        m = shape.search(text)
        if m:
            return make(*(float(g) for g in m.groups()))
    return None


def parse(table):
    """-> [(low, high, row)] or None when the table is not a band table in years."""
    rows = table.get("rows") or []
    if len(rows) < 2:
        return None
    bands = []
    for row in rows:
        found = interval(row[0]) if row else None
        if found is None or len(row) < 2:
            return None
        bands.append((*found, row))
    header = " ".join(str(c) for c in table.get("columns") or [])
    if not YEARS.search(fold(header + " " + " ".join(str(r[0]) for r in rows))):
        return None
    ordered = sorted(bands, key=lambda b: b[0])
    if any(a[1] > b[0] + 1e-6 for a, b in zip(ordered, ordered[1:])):
        return None  # overlapping bands: ambiguous, the code does not choose
    return bands


def pick(table, years):
    for low, high, row in parse(table) or []:
        if low <= years < high:
            return row
    return None


def tables_for(passages):
    """Structured tables of the passages given, by (source_id, locator)."""
    keys = list({(p.source_id, p.locator) for p in passages})
    if not keys:
        return []
    with pool("app").connection() as con:
        rows = con.execute(
            f"SELECT source_id, locator, data FROM app.doc_tables WHERE (source_id, locator) IN ({', '.join(['(%s, %s)'] * len(keys))})",
            [v for k in keys for v in k],
        ).fetchall()
    return [(s, loc, d) for s, loc, d in rows]


def applicable(passages, values):
    """-> {title, source_id, locator, label, value, years, basis} for the first band table of the passages, or None.

    values: {"years_january": int, "years_today": int}, computed from the database.
    """
    if not values:
        return None
    texts = {(p.source_id, p.locator): p.text for p in passages}
    for source_id, locator, table in tables_for(passages):
        if parse(table) is None:
            continue
        january = bool(JANUARY.search(fold(texts.get((source_id, locator), "") + " " + str(table.get("title", "")))))
        basis = "years_january" if january and "years_january" in values else "years_today"
        if basis not in values:
            continue
        row = pick(table, values[basis])
        if row:
            return {
                "title": table.get("title") or source_id,
                "source_id": source_id,
                "locator": locator,
                "label": str(row[0]),
                "value": ", ".join(str(c) for c in row[1:]),
                "years": values[basis],
                "basis": basis,
            }
    return None


def fact(band, lang):
    when = {"years_january": ("au 1er janvier", "on 1 January"), "years_today": ("aujourd'hui", "today")}[band["basis"]]
    if lang == "en":
        return (
            f"Applicable row of the table, chosen by the system from the computed seniority ({band['years']} full years "
            f"{when[1]}): \"{band['label']}\" -> {band['value']}. Give exactly this value."
        )
    return (
        f"Ligne applicable du tableau, choisie par le système à partir de l'ancienneté calculée ({band['years']} ans "
        f"complets {when[0]}) : « {band['label']} » -> {band['value']}. Donne exactement cette valeur."
    )
