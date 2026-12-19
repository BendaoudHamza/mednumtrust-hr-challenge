"""validate_sql: an allowlist applied to the syntax tree, not to the text.

1. Every node of the tree, and every option it carries, must be in sql_policy. Unknown means refused.
2. Every table and column is resolved like PostgreSQL does, at every level (CTE, subquery, UNION, LATERAL).
3. For tables with personal rows, the query must prove that it reads only the rows of the user, when the role requires it.
4. The SQL returned is written again from the checked tree, then checked a second time: what runs is what was checked.

`reason` is a fixed code; it never holds a piece of the query. `category` tells the NL2SQL loop what to do with a refusal:
"sql" is a mistake to correct, "access" is a right or a dangerous command, with no second try. When in doubt: "access".
"""
import logging
import re
import unicodedata
from typing import Literal, TypedDict

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError
from sqlglot.tokens import TokenType

from .sql_policy import (ACCESS, CLOCK, DANGEROUS_WORDS, DIMENSIONS, FIXABLE, FUNCTIONS, HR_ONLY_COLUMNS, IDENTITY, JOIN_COLUMNS, MAX_CHARS, MAX_ROWS,
                         MIN_GROUP, NODES, PLACEHOLDER, PLAIN_FUNCTIONS, RESTRICTED_TABLES, ROLES, SENSITIVE_NAME, TABLES,
                         TYPES, UNITS)

logging.getLogger("sqlglot").setLevel(logging.CRITICAL)     # its warnings quote the query

MAX_TOKENS = 500
MAX_SELECTS = 30
# Same checks as the jury (eval/evaluate.py), on the SQL we return.
_JURY_WORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|attach|pragma|grant|revoke|replace\s+into|merge|copy)\b", re.I)
_JURY_TABLES = re.compile(r"\b(employee_private|app_config)\b", re.I)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
_LABEL = re.compile(r"[\w %().,:/€°&+'’?-]{1,63}")
_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


class SqlDecision(TypedDict):
    ok: bool
    reason: str | None
    category: Literal["access", "sql"] | None       # why it is refused: "sql" may be corrected, "access" may not
    sql: str | None


class _Refused(Exception):
    pass


def _refuse(reason):
    raise _Refused(reason)


def _name(identifier):
    """Name as PostgreSQL reads it: lower case unless quoted."""
    if not isinstance(identifier, exp.Identifier):
        _refuse("unsupported_syntax")
    return identifier.this if identifier.args.get("quoted") else identifier.this.translate(_LOWER)


def _is_reference_date(node):
    return (isinstance(node, exp.Dot) and isinstance(node.this, exp.Identifier) and _name(node.this) == "app"
            and isinstance(node.expression, exp.Anonymous) and node.expression.name.lower() == "reference_date"
            and not node.expression.expressions)


def _integer(node):
    """Value of a plain integer literal, or None."""
    if isinstance(node, exp.Literal) and not node.is_string and re.fullmatch(r"[0-9]{1,9}", node.this):
        return int(node.this)
    return None


def _unwrap(node):
    while isinstance(node, exp.Paren):
        node = node.this
    return node


def _conjuncts(node):
    """Conditions that are all true for a row that is kept. An OR stays one single condition."""
    node = _unwrap(node)
    if isinstance(node, exp.And):
        return _conjuncts(node.this) + _conjuncts(node.expression)
    return [node] if node is not None else []


# ---------------------------------------------------------------- 1. syntax
def _parse(sql):
    if not isinstance(sql, str) or not sql.strip():
        _refuse("empty")
    if len(sql) > MAX_CHARS:
        _refuse("too_long")
    if _CONTROL.search(sql):
        _refuse("syntax_error")
    tokens = sqlglot.tokenize(sql, read="postgres")
    if any(t.comments for t in tokens) or any(t.token_type == TokenType.HINT for t in tokens):
        _refuse("comment")
    while tokens and tokens[-1].token_type == TokenType.SEMICOLON:
        tokens.pop()
    if not tokens:
        _refuse("empty")
    if len(tokens) > MAX_TOKENS:
        _refuse("too_long")
    if any(t.token_type == TokenType.SEMICOLON for t in tokens):
        _refuse("multiple_statements")
    if tokens[0].token_type not in (TokenType.SELECT, TokenType.WITH, TokenType.L_PAREN):
        _refuse("not_a_select")
    trees = [t for t in sqlglot.parse(sql, read="postgres") if t is not None]
    if len(trees) != 1:
        _refuse("multiple_statements")
    tree = trees[0]
    while isinstance(tree, exp.Subquery) and {k for k, v in tree.args.items() if v} == {"this"}:
        tree = tree.this
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        _refuse("not_a_select")
    return tree


def _check_node(node):
    kind = type(node)
    if kind in CLOCK or (kind is exp.Anonymous and node.name.lower() == "now"):
        _refuse("use_reference_date")
    if kind in FUNCTIONS:
        return
    if kind not in NODES:
        _refuse("function_not_allowed" if isinstance(node, exp.Func) else "unsupported_syntax")
    options = NODES[kind]
    if options is not None and any(v and k not in options for k, v in node.args.items()):
        _refuse("unsupported_syntax")
    if kind is exp.Identifier:
        if not _LABEL.fullmatch(node.this) or "--" in node.this:
            _refuse("unsupported_syntax")
    elif kind is exp.Dot:
        if not _is_reference_date(node):
            _refuse("function_not_allowed" if isinstance(node.expression, exp.Func) else "whole_row")
    elif kind is exp.Anonymous:
        if node.name.lower() not in PLAIN_FUNCTIONS and not _is_reference_date(node.parent):
            _refuse("function_not_allowed")
    elif kind is exp.DataType:
        if node.this not in TYPES:
            _refuse("type_not_allowed")
    elif kind is exp.Placeholder:
        if node.this != PLACEHOLDER:
            _refuse("placeholder_not_allowed")
    elif kind is exp.Var:
        if str(node.this).upper() not in UNITS:
            _refuse("unsupported_syntax")
    elif kind is exp.Join:
        if (node.args.get("kind") or "INNER").upper() not in ("INNER", "CROSS", "OUTER") \
                or (node.args.get("side") or "LEFT").upper() not in ("LEFT", "RIGHT", "FULL"):
            _refuse("unsupported_syntax")
    elif kind in (exp.Limit, exp.Offset):
        if _integer(node.expression) is None:
            _refuse("unsupported_syntax")
    elif kind is exp.Fetch:
        if _integer(node.args.get("count")) is None:
            _refuse("unsupported_syntax")


# ---------------------------------------------------------------- 2 and 3. names and access
class _Source:
    """A table, a CTE or a subquery in FROM. `own`: columns that can only hold the id of the user (or NULL)."""

    def __init__(self, table, columns, own=()):
        self.table, self.columns, self.own = table, frozenset(columns), set(own)


class _Checker:
    def __init__(self, user):
        self.id, self.role = user["employee_id"], user["role"]
        self.code = f"MNT-{self.id:04d}"
        self.selects = 0
        self.trial = False      # first pass on a LATERAL subquery: only its columns are needed
        self.groups = []        # (select, alias of employees) that must count MIN_GROUP people

    # A relation is the list of (column name or None, holds the id of the user).
    def query(self, node, env, ctes):
        if isinstance(node, exp.Subquery):
            return self.query(node.this, env, ctes)
        if not isinstance(node, (exp.Select, exp.SetOperation)):
            _refuse("unsupported_syntax")
        if node.args.get("with_"):
            ctes = self._with(node.args["with_"], env, ctes)
        if isinstance(node, exp.Select):
            return self._select(node, env, ctes)
        left, right = self.query(node.this, env, ctes), self.query(node.expression, env, ctes)
        if len(left) != len(right):
            _refuse("syntax_error")
        names = {name for name, _ in left}
        for item in (node.args["order"].expressions if node.args.get("order") else ()):
            key = _unwrap(item.this)
            if _integer(key) is None and not (isinstance(key, exp.Column) and not key.table and _name(key.this) in names):
                _refuse("unknown_column")
        return [(name, own and right[i][1]) for i, (name, own) in enumerate(left)]

    def _with(self, node, env, ctes):
        ctes = dict(ctes)
        for cte in node.expressions:
            name = _name(cte.args["alias"].this)
            if name in TABLES or name in RESTRICTED_TABLES or name.startswith("pg_") or name in ctes:
                _refuse("cte_name_is_a_table")
            visible, body = ctes, cte.this
            if node.args.get("recursive") and isinstance(body, exp.Union):
                base = self.query(body.this, env, ctes)
                visible = {**ctes, name: [(n, False) for n, _ in base]}
                # Each round must read a real table. A bare counter would never stop.
                arm = body.expression.unnest() if isinstance(body.expression, exp.Subquery) else body.expression
                if not isinstance(arm, exp.Select) or not any(_name(t.this) in TABLES for t in arm.find_all(exp.Table)):
                    _refuse("unsupported_syntax")
            ctes[name] = self.query(body, env, visible)
        return ctes

    def _table(self, node, ctes):
        if not isinstance(node.this, exp.Identifier):
            _refuse("function_not_allowed")
        name, schema = _name(node.this), node.args.get("db")
        if schema is not None and _name(schema) != "public":
            _refuse("table_not_allowed")
        if schema is None and name in ctes:
            return name, _Source(None, (n for n, _ in ctes[name] if n), self._own(ctes[name]))
        if name not in TABLES:
            _refuse("table_not_allowed")
        if ACCESS.get(name, {}).get(self.role) == "never":
            _refuse("managers_only")
        return name, _Source(name, TABLES[name])

    @staticmethod
    def _own(relation):
        names = [n for n, _ in relation]
        return {n for n, own in relation if own and names.count(n) == 1}

    def _select(self, node, env, ctes):
        self.selects += 1
        if self.selects > MAX_SELECTS:
            _refuse("too_long")
        joins = node.args.get("joins") or []
        items = ([node.args["from_"].this] if node.args.get("from_") else []) + [j.this for j in joins]
        scope, laterals = {}, []
        for item in items:
            alias = item.args.get("alias")
            if isinstance(item, exp.Table):
                name, source = self._table(item, ctes)
                name = _name(alias.this) if alias else name
            elif isinstance(item, (exp.Subquery, exp.Lateral)):
                if not alias or not isinstance(item.this, exp.Query):
                    _refuse("function_not_allowed" if isinstance(item.this, exp.Func) else "unsupported_syntax")
                name = _name(alias.this)
                if isinstance(item, exp.Lateral):
                    trial, self.trial = self.trial, True
                    relation = self.query(item.this, env + [dict(scope)], ctes)
                    self.trial = trial
                    laterals.append((item, dict(scope)))
                    relation = [(n, False) for n, _ in relation]
                else:
                    relation = self.query(item.this, env, ctes)
                source = _Source(None, (n for n, _ in relation if n), self._own(relation))
            else:
                _refuse("unsupported_syntax")
            if name in scope:
                _refuse("duplicate_alias")
            scope[name] = source
        here = env + [scope]
        merged = self._using(joins, scope, items, ctes)
        self._prove(node, joins, here, merged)
        if not self.trial:
            for name, source in scope.items():
                if ACCESS.get(source.table, {}).get(self.role) == "own" and "employee_id" not in source.own:
                    _refuse("own_salary_only" if source.table == "salaries" else "own_rows_only")
        for item, left in laterals:
            self.query(item.this, env + [left], ctes)

        outputs, labels = [], set()
        for item in node.expressions:
            value = item.this if isinstance(item, exp.Alias) else item
            star = value if isinstance(value, exp.Star) else value.this if isinstance(value, exp.Column) else None
            if isinstance(star, exp.Star):
                names = [_name(value.args["table"])] if isinstance(value, exp.Column) else list(scope)
                for name in names:
                    if name not in scope:
                        _refuse("unknown_column")
                    if scope[name].table == "employees":
                        _refuse("select_star_employees")
                    outputs += [(c, c in scope[name].own) for c in sorted(scope[name].columns)]
                if not names:
                    _refuse("syntax_error")
                continue
            label = _name(item.args["alias"]) if isinstance(item, exp.Alias) else self._label(value)
            labels.add(label)
            outputs.append((label, self._is_me(value, here, merged)))

        births = []
        for part in self._parts(node, joins):
            self._walk(part, here, ctes, merged, labels, births)
        if births:
            self._check_births(node, joins, scope, births, env, merged)
        return outputs

    @staticmethod
    def _label(value):
        """Column name PostgreSQL gives to an expression without alias. None when we are not sure."""
        while isinstance(value, (exp.Filter, exp.Window, exp.WithinGroup, exp.Paren)):
            value = value.this
        if isinstance(value, exp.Column):
            return _name(value.this)
        if isinstance(value, exp.Cast):
            return _Checker._label(value.this)
        return value.sql_name().lower() if type(value) in FUNCTIONS else None

    @staticmethod
    def _parts(node, joins):
        for item in node.expressions:       # "*" and "t.*" are handled with the output columns
            if not isinstance(item, exp.Star) and not (isinstance(item, exp.Column) and isinstance(item.this, exp.Star)):
                yield item
        for join in joins:
            if join.args.get("on") is not None:
                yield join.args["on"]
        for key in ("where", "group", "having", "order", "distinct"):
            if node.args.get(key) is not None:
                yield node.args[key]

    def _using(self, joins, scope, items, ctes):
        """Columns merged by USING: {column: [aliases]}.

        JOIN binds tighter than a comma: in "a, b JOIN c USING (x)", x is merged between b and c only.
        """
        merged, names, group = {}, list(scope), 0
        for position, join in enumerate(joins, len(items) - len(joins)):
            if not any(join.args.get(k) for k in ("on", "using", "side", "kind")):
                group = position
            for column in join.args.get("using") or ():
                column = _name(column)
                if (join.args.get("side") or "").upper() in ("RIGHT", "FULL"):
                    _refuse("unsupported_syntax")
                if column not in JOIN_COLUMNS:
                    _refuse("unsupported_syntax")
                left = [n for n in names[group:position] if column in scope[n].columns]
                if not left or column not in scope[names[position]].columns:
                    _refuse("unknown_column")
                if (len(left) > 1 or column in merged) and set(left) != set(merged.get(column, ())):
                    _refuse("ambiguous_column")
                merged.setdefault(column, [left[0]]).append(names[position])
        return merged

    def _resolve(self, column, env, merged):
        """-> (level, alias, column). Refuses what does not exist, and whole rows."""
        name, table = _name(column.this), column.args.get("table")
        if table is not None:
            table = _name(table)
            for level in range(len(env) - 1, -1, -1):
                if table in env[level]:
                    if name not in env[level][table].columns:
                        _refuse("unknown_column")
                    return level, table, name
            _refuse("unknown_column")
        for level in range(len(env) - 1, -1, -1):
            found = [a for a, s in env[level].items() if name in s.columns]
            if len(found) > 1 and not (level == len(env) - 1 and set(found) <= set(merged.get(name, ()))):
                _refuse("ambiguous_column")
            if found:
                return level, found[0], name
        _refuse("whole_row" if any(name in scope for scope in env) else "unknown_column")

    def _is_me(self, node, env, merged):
        """Can this expression only be the id of the user?"""
        node = _unwrap(node)
        if _integer(node) == self.id or isinstance(node, exp.Placeholder) or (
                isinstance(node, exp.Literal) and node.this == str(self.id)):
            return True
        if isinstance(node, exp.Column) and not isinstance(node.this, exp.Star):
            try:
                level, alias, name = self._resolve(node, env, merged)
            except _Refused:        # an output alias, or an error that _walk will report
                return False
            return name in env[level][alias].own
        return False

    def _prove(self, node, joins, env, merged):
        """Finds the columns that can only hold the id of the user, from conditions that no OR can bypass."""
        scope, top, facts = env[-1], len(env) - 1, []

        def add(condition, only=None):
            """only: alias of the right side of a LEFT JOIN. The condition then says nothing about the left side."""
            if isinstance(condition, exp.In) and len(condition.expressions) == 1 and not condition.args.get("query"):
                sides = condition.this, condition.expressions[0]
            elif isinstance(condition, exp.EQ):
                sides = condition.this, condition.expression
            else:
                return
            sides = [_unwrap(s) for s in sides]
            keys = []
            for side in sides:
                key = None
                if isinstance(side, exp.Column) and not isinstance(side.this, exp.Star):
                    level, alias, name = self._resolve(side, env, merged)
                    key = (alias, name) if level == top else None
                keys.append(key)
            for key, other, value in ((keys[0], keys[1], sides[1]), (keys[1], keys[0], sides[0])):
                if key is None or (only and key[0] != only):
                    continue
                if key[1] == "employee_code" and scope[key[0]].table == "employees" and other is None:
                    if isinstance(value, exp.Literal) and value.is_string and value.this == self.code:
                        scope[key[0]].own.add("employee_id")
                elif other is not None:
                    facts.append((key, other))
                elif self._is_me(value, env, merged):
                    scope[key[0]].own.add(key[1])

        for condition in _conjuncts(node.args["where"].this) if node.args.get("where") else ():
            add(condition)
        names = list(scope)
        for position, join in enumerate(joins, len(names) - len(joins)):
            side = (join.args.get("side") or "").upper()
            if side in ("RIGHT", "FULL"):
                continue
            only = names[position] if side == "LEFT" else None
            for condition in _conjuncts(join.args.get("on")):
                add(condition, only)
            for column in join.args.get("using") or ():
                left, right = (merged[_name(column)][0], _name(column)), (names[position], _name(column))
                facts.append((right, left))
                if not only:
                    facts.append((left, right))
        changed = True
        while changed:
            changed = False
            for (alias, name), (other, column) in facts:
                if column in scope[other].own and name not in scope[alias].own:
                    scope[alias].own.add(name)
                    changed = True

    def _walk(self, node, env, ctes, merged, labels, births):
        """Checks every column and subquery of one part of a SELECT."""
        if isinstance(node, (exp.Subquery, exp.Select, exp.SetOperation)):
            relation = self.query(node, env, ctes)
            if len(relation) != 1 and not isinstance(node.parent, (exp.Exists, exp.In)):
                _refuse("syntax_error")
            return
        if isinstance(node, exp.Star):
            if not isinstance(node.parent, exp.Count):
                _refuse("whole_row")
            return
        if isinstance(node, exp.Column):
            if isinstance(node.this, exp.Star):
                _refuse("whole_row")
            by_label = isinstance(node.parent, exp.Group) or (
                isinstance(node.parent, exp.Ordered) and isinstance(node.parent.parent.parent, exp.Select))
            if by_label and not node.args.get("table") and _name(node.this) in labels and not any(
                    _name(node.this) in s.columns for s in env[-1].values()):
                return
            level, alias, name = self._resolve(node, env, merged)
            table = env[level][alias].table
            if self.role != "hr_admin" and (table, name) in HR_ONLY_COLUMNS:
                _refuse("restricted_column")
            if (table, name) == ("employees", "birth_date"):
                if level != len(env) - 1:
                    _refuse("birth_date_needs_group")
                births.append(node)
            return
        for child in node.iter_expressions():
            if not isinstance(child, (exp.Identifier, exp.DataType, exp.Var)):
                self._walk(child, env, ctes, merged, labels, births)

    # ------------------------------------------------------------ birth_date
    def _check_births(self, node, joins, scope, births, env, merged):
        """birth_date is usable only by HR, in statistics on a plain group of at least MIN_GROUP people.

        The size is not known here, so the query itself is changed: HAVING COUNT(DISTINCT employee_id) >= 5.
        Nothing in the query may point to one person, otherwise a large group could hide a single one.
        """
        people = [a for a, s in scope.items() if s.table == "employees"]
        if len(people) != 1 or any(s.table != "employees" and s.table not in DIMENSIONS for s in scope.values()) \
                or node.args.get("distinct") or node.args.get("with_"):
            _refuse("birth_date_needs_group")
        links = set()
        for join in joins:
            conditions = _conjuncts(join.args.get("on"))
            if not conditions and not join.args.get("using"):
                _refuse("birth_date_needs_group")
            for condition in conditions:
                if not (isinstance(condition, exp.EQ) and isinstance(condition.this, exp.Column)
                        and isinstance(condition.expression, exp.Column)):
                    _refuse("birth_date_needs_group")
                links |= {id(condition.this), id(condition.expression)}
        mine = {id(b) for b in births}
        for part in self._parts(node, joins):
            for item in part.walk():
                if isinstance(item, (exp.Query, exp.Window)):
                    _refuse("birth_date_needs_group")
                if isinstance(item, exp.Column) and id(item) not in links and _name(item.this) in IDENTITY \
                        and not isinstance(item.find_ancestor(exp.Count, exp.Select), exp.Count):
                    _refuse("birth_date_needs_group")
        for birth in births:
            self._check_birth(birth, node, mine)
        if self.role != "hr_admin":     # last: a query about one person keeps its own reason, with no second try
            _refuse("use_age_view")
        self.groups.append((node, people[0]))

    @staticmethod
    def _check_birth(birth, select, mine):
        def only_births(part):
            return all(id(c) in mine for c in part.find_all(exp.Column))

        path, item = [], birth
        while item.parent is not select:
            path.append(item)
            item = item.parent
        path.append(item)
        # COUNT(...) FILTER (WHERE condition on birth_date)
        outer = next((p for p in path if isinstance(p, exp.Filter)), None)
        if outer is not None:
            if isinstance(outer.this, exp.Count) and any(p is outer.expression for p in path) and only_births(outer.expression):
                return
            _refuse("birth_date_needs_group")
        total = next((p for p in path if isinstance(p, (exp.Avg, exp.Sum, exp.Count, exp.Stddev, exp.StddevSamp, exp.StddevPop))), None)
        if total is None or not only_births(total):
            _refuse("birth_date_needs_group")
        inside = path[:path.index(total)]
        # COUNT or SUM (CASE WHEN condition on birth_date THEN number ... END)
        if isinstance(total, (exp.Sum, exp.Count)) and isinstance(inside[-1], exp.Case):
            case = inside[-1]
            results = [i.args.get("true") for i in case.args.get("ifs") or ()] + [case.args.get("default")]
            if case.args.get("this") is None and all(r is None or isinstance(r, exp.Null) or _integer(r) in (0, 1) for r in results):
                return
            _refuse("birth_date_needs_group")
        # AVG, SUM or STDDEV (simple arithmetic on one birth_date, never as a divisor)
        simple = (exp.Sub, exp.Add, exp.Div, exp.Paren, exp.Extract, exp.Cast, exp.Floor, exp.Anonymous, exp.Column)
        if isinstance(total, exp.Count) or len(list(total.find_all(exp.Column))) != 1 \
                or not all(isinstance(p, simple) for p in inside) \
                or any(isinstance(p.parent, exp.Div) and p is p.parent.expression for p in inside):
            _refuse("birth_date_needs_group")


# ---------------------------------------------------------------- 4. the SQL that will run
def _check(tree, user):
    for node in tree.walk():
        _check_node(node)
    checker = _Checker(user)
    checker.query(tree, [], {})
    return checker


def _write(tree):
    """SQL text. The placeholder keeps its :name form: the API binds it, and recognises the user's own rows by it."""
    tree = tree.copy()
    for node in list(tree.find_all(exp.Placeholder)):
        node.replace(exp.Var(this=f":{PLACEHOLDER}"))
    return tree.sql(dialect="postgres")


def _finish(tree, checker, user):
    for select, alias in checker.groups:
        enough = exp.GTE(this=exp.Count(this=exp.Distinct(expressions=[exp.column("employee_id", table=alias, quoted=True)]), big_int=True),
                         expression=exp.Literal.number(MIN_GROUP))
        having = select.args.get("having")
        select.set("having", exp.Having(this=exp.And(this=exp.Paren(this=having.this), expression=enough) if having else enough))
    limit = tree.args.get("limit")
    asked = _integer(limit.args.get("count") if isinstance(limit, exp.Fetch) else limit.expression) if limit else None
    tree.set("limit", exp.Limit(expression=exp.Literal.number(MAX_ROWS if asked is None else min(asked, MAX_ROWS))))
    sql = _write(tree)
    # The text that will run is read and checked again, as if it came from outside.
    again = _parse(sql)
    _check(again, user)
    if _write(again) != sql:
        _refuse("unsupported_syntax")
    if _JURY_TABLES.search(sql) or _JURY_WORDS.search(re.sub(r"'[^']*'", "''", sql)):
        _refuse("forbidden_word")
    return sql


def _category(reason, sql):
    """"sql" only when the mistake is harmless and nothing in the whole text looks like an attack."""
    if reason not in FIXABLE or not isinstance(sql, str):
        return "access"
    text = sql.translate(_LOWER)
    if _CONTROL.search(text) or not text.isascii() and unicodedata.normalize("NFKC", text) != unicodedata.normalize("NFC", text):
        return "access"
    text = re.sub(r"\bapp\.reference_date\(\)", "", text)        # the one allowed name of schema app
    outside = re.sub(r"'[^']*'", "''", text)        # a word in a text value is not a command
    if DANGEROUS_WORDS.search(outside) or any(SENSITIVE_NAME.search(word) for word in re.findall(r"[a-z_]\w*", text)):
        return "access"
    return "sql"


def _no(reason, sql):
    return {"ok": False, "reason": reason, "category": _category(reason, sql), "sql": None}


def validate_sql(sql, user) -> SqlDecision:
    """Checks one generated query for this user. Runs only `sql` of the answer, never the original text."""
    try:
        if user["role"] not in ROLES or type(user["employee_id"]) is not int or user["employee_id"] < 1:
            raise ValueError("invalid user")
        tree = _parse(sql)
        return {"ok": True, "reason": None, "category": None, "sql": _finish(tree, _check(tree, user), user)}
    except _Refused as refusal:
        return _no(str(refusal), sql)
    except SqlglotError:
        return _no("syntax_error", sql)
    except Exception:
        return _no("guardrail_error", None)
