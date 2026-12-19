"""What generated SQL may read. Everything that is not named here is refused.

Source: data/hris/schema.sql and the access matrix of data/nl2sql_seed/business_rules.md.
To open a new view: add its columns to VIEWS and, if a role must not read it, to ACCESS.
"""
import re

from sqlglot import exp

ROLES = ("employee", "manager", "hr_admin")
MAX_ROWS = 200
MAX_CHARS = 4000
MIN_GROUP = 5
PLACEHOLDER = "current_employee_id"

TABLES = {name: frozenset(columns.split()) for name, columns in {
    "sites": "site_id name city country",
    "departments": "department_id code name cost_center head_employee_id",
    "job_positions": "position_id title job_family grade is_manager",
    "salary_grid": "grade min_salary max_salary status_label",
    "employees": "employee_id employee_code first_name last_name work_email gender birth_date hire_date termination_date "
                 "termination_reason contract_type department_id position_id manager_id site_id work_mode fte status",
    "salaries": "salary_id employee_id effective_date base_salary bonus_target_pct change_reason",
    "leave_types": "leave_type_code label paid",
    "leave_requests": "request_id employee_id leave_type_code start_date end_date working_days status approver_id created_at",
    "leave_balances": "employee_id year leave_type_code accrued_days taken_days carried_over_days",
    "trainings": "training_id title category provider duration_hours cost_eur mandatory",
    "training_enrollments": "enrollment_id employee_id training_id session_date status score",
    "performance_reviews": "review_id employee_id review_year reviewer_id rating objectives_met_pct comments",
    "job_postings": "posting_id title department_id position_id site_id open_date close_date status headcount",
    "applications": "application_id posting_id candidate_ref source stage applied_date last_update",
}.items()}
# Aggregates of 5 people or more, made by the database (solution/db/access). No column names a person.
VIEWS = {name: frozenset(columns.split()) for name, columns in {
    "v_my_team_salary": "headcount avg_base_salary",
    "v_age_by_department": "department headcount avg_age",
    "v_age_by_site": "site headcount avg_age",
}.items()}
TABLES |= VIEWS
RESTRICTED_TABLES = frozenset(("employee_private", "app_config"))
RESTRICTED_COLUMNS = frozenset("national_id iban personal_email phone home_address medical_notes config_key config_value".split())

# "own": the query must prove that it reads only the rows of the authenticated user.
# A role that is not listed reads the table; for a manager, row-level security then keeps only the team.
# "never": this role does not read it. Team salary statistics of a manager come from v_my_team_salary only.
ACCESS = {
    "salaries": {"employee": "own", "manager": "own"},
    "leave_requests": {"employee": "own"},
    "leave_balances": {"employee": "own"},
    "training_enrollments": {"employee": "own"},
    "performance_reviews": {"employee": "own"},
    "v_my_team_salary": {"employee": "never"},
}
# Columns of the open directory that are not directory data. `status` tells who is on leave today:
# "active employee" is termination_date IS NULL (rule R1), which stays available.
HR_ONLY_COLUMNS = frozenset((("employees", "termination_reason"), ("employees", "status")))

# birth_date: aggregates only, and for HR only. Two averages on groups that differ by one person give the age of that person, and
# no check of a single query can see it: employees and managers have the views. In a query of HR, these tables hold one row per employee at most once joined,
# so they cannot give more weight to one person.
DIMENSIONS = frozenset(("sites", "departments", "job_positions", "salary_grid"))
IDENTITY = frozenset(("employee_id", "employee_code", "first_name", "last_name", "work_email", "head_employee_id"))

JOIN_COLUMNS = frozenset(("employee_id", "department_id", "position_id", "site_id", "training_id", "posting_id", "grade",
                          "leave_type_code", "year"))                                      # allowed in USING (...)

TYPES = frozenset(exp.DataType.Type[t] for t in (
    "INT", "BIGINT", "SMALLINT", "DECIMAL", "FLOAT", "DOUBLE", "TEXT", "VARCHAR", "CHAR", "DATE", "TIMESTAMP", "INTERVAL", "BOOLEAN"))
UNITS = frozenset("YEAR MONTH DAY WEEK QUARTER DOW ISODOW DOY ISOYEAR EPOCH DECADE HOUR MINUTE SECOND "
                  "YEARS MONTHS DAYS WEEKS HOURS MINUTES SECONDS".split())
PLAIN_FUNCTIONS = frozenset(("age", "make_date"))       # functions without a class of their own in the parser

# Syntax nodes, with the options each may carry. None: no option to check.
NODES = {
    exp.Select: {"expressions", "from_", "joins", "where", "group", "having", "order", "limit", "offset", "distinct", "with_"},
    **dict.fromkeys((exp.Union, exp.Except, exp.Intersect), {"this", "expression", "distinct", "order", "limit", "offset", "with_"}),
    exp.With: {"expressions", "recursive"}, exp.CTE: {"this", "alias"}, exp.Subquery: {"this", "alias"},
    exp.From: {"this"}, exp.Table: {"this", "db", "alias"}, exp.TableAlias: {"this"}, exp.Lateral: {"this", "alias"},
    exp.Join: {"this", "on", "using", "side", "kind"}, exp.Column: {"this", "table"}, exp.Star: set(),
    exp.Identifier: {"this", "quoted"}, exp.Alias: {"this", "alias"}, exp.Literal: {"this", "is_string"},
    exp.Where: {"this"}, exp.Having: {"this"}, exp.Group: {"expressions"}, exp.Order: {"this", "expressions"},
    exp.Ordered: {"this", "desc", "nulls_first"}, exp.Limit: {"expression"}, exp.Offset: {"expression"},
    exp.Fetch: {"direction", "count", "limit_options"}, exp.LimitOptions: {"rows"},
    exp.Distinct: {"on", "expressions"}, exp.Tuple: {"expressions"}, exp.In: {"this", "expressions", "query"},
    exp.DataType: {"this", "expressions", "nested"}, exp.DataTypeParam: {"this"}, exp.Anonymous: {"this", "expressions"},
    exp.Window: {"this", "partition_by", "order", "spec", "over"}, exp.Filter: {"this", "expression"},
    exp.WithinGroup: {"this", "expression"}, exp.Dot: {"this", "expression"}, exp.Placeholder: {"this"}, exp.Var: {"this"},
    **dict.fromkeys((
        exp.WindowSpec, exp.Paren, exp.And, exp.Or, exp.Not, exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is, exp.Null,
        exp.Boolean, exp.Between, exp.Like, exp.ILike, exp.Exists, exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.Neg,
        exp.DPipe, exp.Interval, exp.Case, exp.If, exp.NullSafeEQ, exp.NullSafeNEQ)),
}
# Not here on purpose: anything that builds JSON, XML or arrays (they would carry a whole row), and repeat/lpad (memory).
FUNCTIONS = frozenset((
    exp.Count, exp.Sum, exp.Avg, exp.Min, exp.Max, exp.Round, exp.Coalesce, exp.Nullif, exp.Abs, exp.Ceil, exp.Floor,
    exp.Extract, exp.TimestampTrunc, exp.DateTrunc, exp.Date, exp.Cast, exp.Lower, exp.Upper, exp.Initcap, exp.Trim,
    exp.Length, exp.Substring, exp.Concat, exp.ConcatWs, exp.GroupConcat, exp.TimeToStr, exp.ToChar, exp.Greatest,
    exp.Least, exp.RowNumber, exp.Rank, exp.DenseRank, exp.Lag, exp.Lead, exp.FirstValue, exp.LastValue, exp.Ntile,
    exp.PercentileCont, exp.PercentileDisc, exp.Stddev, exp.StddevSamp, exp.StddevPop, exp.Variance, exp.VariancePop,
    exp.Left, exp.Right))
# These answer with the date of the server, not with the reference date of the HR data.
CLOCK = (exp.CurrentDate, exp.CurrentTimestamp, exp.CurrentTime, exp.CurrentDatetime, exp.Localtime, exp.Localtimestamp)

# `category` of a refusal: "sql" is a mistake that the model may correct, "access" is a right or a dangerous command, never retried.
# Only these reasons are "sql". Any other one, a new one included, is "access".
FIXABLE = frozenset((
    "empty", "too_long", "syntax_error", "comment", "unsupported_syntax", "table_not_allowed", "function_not_allowed", "type_not_allowed",
    "placeholder_not_allowed", "use_reference_date", "cte_name_is_a_table", "duplicate_alias", "unknown_column", "ambiguous_column",
    "select_star_employees", "use_age_view"))
# Even for a fixable reason, a query that names one of these is "access".
SENSITIVE_NAME = re.compile(
    r"\A(?:pg_|lo_|dblink|xp_|inet_|has_\w+_privilege|information_schema|app\Z|reg[a-z]+\Z|oid\Z|ctid|xmin|xmax|cmin|cmax|tableoid)|"
    r"set_config|current_setting|_to_xml|xmltable|current_(?:user|role|schema|catalog|database)|session_user|\Auser\Z|version\Z|"
    r"json|\Axml|\Arow\Z|\A(?:repeat|[lr]pad|generate_series|nextval|setval|encode|decode|convert_\w+)\Z|"      # whole rows, memory, sequences
    r"private|config|secret|password|passwd|credential|token|api_?key|national_id|\Anir\Z|iban|personal_e?mail|\Aphone|home_address|medical|"
    r"schema_migrations|\Ainteractions\Z|\Afeedback\Z|\Akb_")
DANGEROUS_WORDS = re.compile(
    r"\b(?:insert|update|delete|drop|alter|truncate|create|attach|grant|revoke|merge|copy|call|execute|prepare|listen|notify|vacuum|lock|set|reset|"
    r"do|into|returning|security|role|for\s+(?:no\s+key\s+)?(?:update|share|key)|tablesample)\b", re.I)

# Every possible `reason`, with a hint the NL2SQL loop can give to the model. Fixed texts: nothing from the query.
HINTS = {
    "empty": "Write one SELECT query.",
    "too_long": "Write a shorter and simpler query.",
    "syntax_error": "Fix the PostgreSQL syntax.",
    "comment": "Remove every comment.",
    "multiple_statements": "Write exactly one statement.",
    "not_a_select": "Start with SELECT or WITH. Only reading is possible.",
    "unsupported_syntax": "Use plain SQL: SELECT, JOIN ... ON, WHERE, GROUP BY, HAVING, ORDER BY, LIMIT with a number, simple casts.",
    "table_not_allowed": "Use only the tables of the given schema.",
    "function_not_allowed": "Use only standard PostgreSQL aggregates, date, text and window functions.",
    "type_not_allowed": "Cast only to int, numeric, text, date, timestamp, interval or boolean.",
    "placeholder_not_allowed": "The only placeholder is :current_employee_id.",
    "use_reference_date": "Use app.reference_date() for the current date.",
    "cte_name_is_a_table": "Give the CTE a name that is not the name of a table.",
    "duplicate_alias": "Give each table a different alias.",
    "unknown_column": "This column does not exist in the tables of this level. Check the schema and the aliases.",
    "ambiguous_column": "Prefix each column with the alias of its table.",
    "select_star_employees": "List the needed columns of employees instead of *.",
    "whole_row": "Select columns, not a whole row.",
    "restricted_column": "This column is for HR only. For active employees, use termination_date IS NULL.",
    "birth_date_needs_group": "Use birth_date only inside AVG or COUNT(*) FILTER (WHERE ...), on a group, without names, identifiers or "
                              "subqueries.",
    "use_age_view": "Do not use birth_date. Use v_age_by_department (department, headcount, avg_age) or v_age_by_site (site, headcount, avg_age).",
    "managers_only": "This view is for managers and HR.",
    "own_salary_only": "Add employee_id = :current_employee_id on salaries, in the same SELECT, joined to the rest with AND.",
    "own_rows_only": "Add employee_id = :current_employee_id on this table, in the same SELECT, joined to the rest with AND.",
    "forbidden_word": "Rename the alias, or remove the restricted name.",
    "guardrail_error": "Internal error. Do not retry.",
}
