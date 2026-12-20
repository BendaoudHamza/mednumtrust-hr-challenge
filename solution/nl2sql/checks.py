"""Corrections and rules of our own, applied before the guardrail validator."""

import re

import sqlglot
from sqlglot import exp

from core.config import REFERENCE_DATE
from nl2sql.text import fold

TODAY = f"DATE '{REFERENCE_DATE.isoformat()}'"
CLOCK = tuple(
    getattr(exp, n)
    for n in ("CurrentDate", "CurrentTimestamp", "CurrentTime", "CurrentDatetime", "Localtimestamp", "Localtime")
    if hasattr(exp, n)
)
# Clock functions sqlglot does not give a class of their own. Every clock is replaced by the reference date 2026-12-01.
CLOCK_NAMES = {"now", "clock_timestamp", "statement_timestamp", "transaction_timestamp", "timeofday"}


def _today():
    return sqlglot.parse_one(TODAY, read="postgres")


def freeze_clock(sql):
    """The system clock becomes the reference date. age(x) counts too: PostgreSQL measures it from today."""
    if not re.search(r"current_|now\b|local|clock|timestamp|timeofday|today|\bage\s*\(", sql, re.I):
        return sql
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return sql  # the validator reports the syntax error
    changed = False
    for node in list(tree.find_all(*CLOCK, exp.Anonymous, exp.Literal)):
        if isinstance(node, exp.Anonymous):
            name = node.name.lower()
            if name == "age" and len(node.expressions) == 1:
                node.set("expressions", [_today(), node.expressions[0].copy()])
                changed = True
                continue
            if name not in CLOCK_NAMES:
                continue
        elif isinstance(node, exp.Literal) and not (
            node.is_string and node.this.lower() in ("now", "today") and isinstance(node.parent, exp.Cast)
        ):
            continue
        target = node.parent if isinstance(node, exp.Literal) else node
        if target is tree:
            continue
        target.replace(_today())
        changed = True
    return tree.sql(dialect="postgres") if changed else sql


def repair_aliases(sql, columns):
    """Moves a column to the right alias when there is only one possibility: saves a model call of several seconds.

    columns: {table: set of column names}. The result is validated like any other query.
    """
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return sql
    changed = False
    for column in tree.find_all(exp.Column):
        select = column.find_ancestor(exp.Select)
        if not select or not column.table:
            continue
        sources = [getattr(select.args.get("from_") or select.args.get("from"), "this", None)]
        sources += [j.this for j in select.args.get("joins") or []]
        here = {s.alias_or_name.lower(): s.name.lower() for s in sources if isinstance(s, exp.Table)}
        alias, name = column.table.lower(), column.name.lower()
        if alias in here:
            if here[alias] not in columns or name in columns[here[alias]]:
                continue  # a CTE, or a correct column
            owners = [a for a, t in here.items() if name in columns.get(t, ())]
        else:  # "salary_grid.grade" although the table was renamed "g"
            owners = [a for a, t in here.items() if t == alias and name in columns.get(t, ())]
        if len(owners) == 1 and len(here) == len([s for s in sources if s is not None]):
            column.set("table", exp.to_identifier(owners[0]))
            changed = True
    return tree.sql(dialect="postgres") if changed else sql


def style_problem(sql):
    """Message for the model, or None."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return None
    for star in tree.find_all(exp.Star):
        if not isinstance(star.parent, exp.Count):
            return "SELECT * is not allowed: name only the columns that the question asks for"
    return None


# Filters that must come from the question: a small model sometimes copies them from an example.
GROUNDED = {"city", "first_name", "last_name", "employee_code"}


def invented_filter(sql, *known):
    """Message for the model when a place, a department or a person is filtered that nobody mentioned."""
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return None
    text = f" {fold(' '.join(known))} "
    if not re.search(r" (dernier|derniere|last|previous|precedent|precedente|passe|passee|depuis|since|ans|years) ", text):
        for value in tree.find_all(exp.Literal):
            year = re.match(r"((?:19|20)\d\d)-\d\d-\d\d", value.this) if value.is_string else None
            if year and int(year[1]) != REFERENCE_DATE.year and year[1] not in text:
                return f"the question does not mention {year[1]}: remove this date filter"
    aliases = {t.alias_or_name.lower(): t.name.lower() for t in tree.find_all(exp.Table)}
    for node in tree.find_all(exp.EQ, exp.In, exp.Like, exp.ILike):
        column = node.this
        if not isinstance(column, exp.Column):
            continue
        if column.name.lower() == "work_mode" and not re.search(
            r" (teletravail\w*|remote\w*|hybrid\w*|presentiel|onsite|on site|sur site|distance|domicile|home|office|bureau|mode) ", text
        ):
            return "the question does not mention the work mode: remove this filter"
        if column.name.lower() == "mandatory" and not re.search(r" (obligat|mandat|facultat|option|compuls|requi)", text):
            return "the question does not mention mandatory trainings: remove this filter and any join it needed"
        name, table = column.name.lower(), aliases.get(column.table.lower(), "")
        if name not in GROUNDED and (table, name) not in {("departments", "code"), ("departments", "name"), ("sites", "name")}:
            continue
        for value in node.find_all(exp.Literal):
            words = fold(value.this).split()
            if value.is_string and words and not any(f" {w} " in text for w in words):
                return f"the question does not mention '{value.this}': remove this filter and any join it needed"
    return None


def _edge(text):
    left, right = (side.strip() for side in text.split("="))
    return frozenset((left, right))


# Days taken and the remaining balance are two metrics of the same table (remaining = accrued + carried over
# - taken). The model sometimes computes the balance for "how many days did I take" because leave questions
# are mostly about balances; the question's own words decide which one was asked.
ASKS_TAKEN = re.compile(r"\b(pris|prises?|pose|poses|posees?|consommes?|consommees?|taken|took|take|used)\b")
ASKS_LEFT = re.compile(r"\b(soldes?|balances?|restants?|restantes?|reste\w*|remaining|left)\b")


def metric(sql):
    """ "taken", "remaining" or None, from the first selected expression of a leave query."""
    m = re.search(r"\bselect\b(.*?)\bfrom\b", sql or "", re.I | re.S)
    head = m[1].lower() if m else ""
    if "taken_days" not in head:
        return None
    return "remaining" if re.search(r"accrued_days|carried_over_days", head) else "taken"


def wrong_metric(sql, question):
    """A reason when the query computes the balance for a question about days taken, or the reverse. -> str | None"""
    text = fold(question or "")
    taken, left = bool(ASKS_TAKEN.search(text)), bool(ASKS_LEFT.search(text))
    if taken == left:
        return None
    if taken and metric(sql) == "remaining":
        return "the question asks for the days taken, not the balance: select taken_days only"
    if left and metric(sql) == "taken":
        return "the question asks for the remaining balance: select accrued_days + carried_over_days - taken_days"
    return None


def undocumented_join(sql, docs):
    """A JOIN between two different tables on columns that no documented key links (kb docs, "joins").

    Two tables that each reference employees are not linked to each other: "training_enrollments JOIN leave_requests ON
    employee_id" multiplies the rows of one by the other and filters on something the question did not ask. Joins of a
    table with itself (colleagues of one department) and joins on subqueries or CTEs are left to the other checks.
    -> the reason, for the self-correction, or None.
    """
    documented = {_edge(j) for doc in docs.values() for j in doc.get("joins", [])}
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        return None
    ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    aliases = {}
    for table in tree.find_all(exp.Table):
        if table.name in docs and table.name not in ctes:
            aliases[table.alias_or_name] = table.name
    for join in tree.find_all(exp.Join):
        on = join.args.get("on")
        if on is None:
            continue
        for eq in on.find_all(exp.EQ):
            left, right = eq.left, eq.right
            if not (isinstance(left, exp.Column) and isinstance(right, exp.Column) and left.table and right.table):
                continue
            a, b = aliases.get(left.table), aliases.get(right.table)
            if not a or not b or a == b:
                continue
            if _edge(f"{a}.{left.name} = {b}.{right.name}") not in documented:
                keys = sorted(j for j in {j for doc in (docs[a], docs[b]) for j in doc.get("joins", [])})
                return (
                    f"undocumented join {a}.{left.name} = {b}.{right.name}: these two tables are not linked by a key. "
                    f"Use only these joins: {'; '.join(keys)}. Join another table only if the question asks for "
                    "its data, never to add a filter it did not ask for."
                )
    return None


def unknown_columns(sql, columns):
    """Which columns of the query exist in none of its tables, and the columns it may use: for a correction that names them.

    Used only after the validator rejected the query for an unknown column; its own message does not name the column, and
    the model then tends to send the same query again. columns: {table: set of column names}. -> text, or "".
    """
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        return ""
    ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    aliases = {}
    for table in tree.find_all(exp.Table):
        if table.name not in columns or table.name in ctes:
            return ""  # a CTE, a subquery or a view: its columns are not known here
        aliases[table.alias_or_name] = table.name
    if not aliases or tree.find(exp.Subquery):
        return ""
    named = {a.alias for a in tree.find_all(exp.Alias)}
    every = set().union(*(columns[t] for t in aliases.values()))
    unknown = []
    for column in tree.find_all(exp.Column):
        name = column.name
        if not name or isinstance(column.this, exp.Star):
            continue
        if column.table:
            table = aliases.get(column.table)
            bad = table is not None and name not in columns[table]
        else:
            bad = name not in every and name not in named
        if bad and column.sql() not in unknown:
            unknown.append(column.sql())
    if not unknown:
        return ""
    tables = "; ".join(f"{alias} = {table} ({', '.join(sorted(columns[table]))})" for alias, table in aliases.items())
    return f"Unknown column(s): {', '.join(unknown)}. Columns you may use: {tables}. Qualify each column with its alias."


def drop_unused_join(sql, docs):
    """Removes a JOIN that no documented key supports when nothing else in the query uses its table.

    "leave_requests l JOIN leave_balances b ON b.employee_id = l.employee_id" with no column of b anywhere else multiplies
    the rows and filters on nothing that was asked: removing it gives the query the question meant. A join whose table
    is used, or whose condition is documented, is left to undocumented_join and the self-correction. -> sql
    """
    if not undocumented_join(sql, docs):
        return sql
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except Exception:
        return sql
    documented = {_edge(j) for doc in docs.values() for j in doc.get("joins", [])}
    ctes = {c.alias_or_name for c in tree.find_all(exp.CTE)}
    aliases = {t.alias_or_name: t.name for t in tree.find_all(exp.Table) if t.name in docs and t.name not in ctes}
    changed = False
    for join in list(tree.find_all(exp.Join)):
        table, on = join.this, join.args.get("on")
        if not isinstance(table, exp.Table) or table.name not in docs or on is None:
            continue
        alias = table.alias_or_name
        undocumented = False
        for eq in on.find_all(exp.EQ):
            left, right = eq.left, eq.right
            if isinstance(left, exp.Column) and isinstance(right, exp.Column) and left.table and right.table:
                a, b = aliases.get(left.table), aliases.get(right.table)
                if a and b and a != b and _edge(f"{a}.{left.name} = {b}.{right.name}") not in documented:
                    undocumented = True
        if not undocumented:
            continue
        own = {c["name"] for c in docs[table.name].get("columns", [])}
        elsewhere = [
            c
            for c in tree.find_all(exp.Column)
            if c.find_ancestor(exp.Join) is not join and (c.table == alias or (not c.table and c.name in own))
        ]
        if elsewhere:
            continue
        join.pop()
        changed = True
    if not changed:
        return sql
    out = re.sub(r"%\((\w+)\)s", r":\1", tree.sql(dialect="postgres"))  # the placeholder as the rest of the code reads it
    return out if not undocumented_join(out, docs) else sql
