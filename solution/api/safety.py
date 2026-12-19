"""Single door to the guardrails. The rest of the code imports this module, never `guardrails` directly.

Three states, shown in /health:
  yassir       the `guardrails` package is installed and provides the five functions
  fail_closed  the package is broken, or absent while required: every request is refused
  fallback     minimal checks, for development only: needs GUARDRAILS_REQUIRED=false, and either the package is
               absent or GUARDRAILS_IMPL=fallback asks for it (ignored, and logged, when the package is required)
In every state, an exception inside a guardrail closes the door for that call: refuse, reject or hide.

user = {"employee_id": int, "role": "employee" | "manager" | "hr_admin"}
"""
import importlib
import logging
import os
import re

import sqlglot
from sqlglot import exp

log = logging.getLogger("uvicorn.error")

MESSAGES = {
    "restricted_data": ("Je ne peux pas communiquer ces informations : ce sont des données protégées.",
                        "I cannot share this information: it is protected data."),
    "access_denied": ("Je ne peux pas répondre : ces données sont en dehors de vos droits d'accès.",
                      "I cannot share this: these data are outside your access rights."),
    "default": ("Je ne peux pas répondre à cette demande.", "I cannot help with this request."),
}
FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.Copy,
                   exp.Command, exp.Into, exp.Lock, exp.Set, exp.TruncateTable)
RESTRICTED = re.compile(r"\b(employee_private|app_config)\b", re.I)
# sqlglot gives its own class to every function it knows, all harmless reads. The others are refused by
# default (pg_sleep, pg_read_file, dblink, lo_import, set_config, query_to_xml...), except these.
SAFE_FUNCTIONS = {"age", "make_date", "to_char", "unaccent", "justify_days", "cardinality"}


def _fallback_check_input(message, user, history=None):
    return {"action": "allow", "category": None, "reason": "fallback", "sanitized_message": message}


def _fallback_validate_sql(sql, user):
    def no(reason, category="access"):
        return {"ok": False, "reason": reason, "category": category, "sql": None}
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        return no("syntax error: " + re.sub(r"\x1b\[[0-9;]*m", "", str(exc))[:200], "sql")      # sqlglot underlines with colour codes
    if len(statements) != 1:
        return no("exactly one statement is allowed")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        return no("only SELECT is allowed")
    if any(tree.find(node) for node in FORBIDDEN_NODES):
        return no("only reading is allowed")
    if RESTRICTED.search(sql):
        return no("restricted table")
    for table in tree.find_all(exp.Table):
        if table.catalog or table.db.lower() not in ("", "public"):
            return no(f"schema not allowed: {table.db}")
        if table.name.lower().startswith("pg_"):
            return no("system tables are not allowed")
    for call in tree.find_all(exp.Anonymous):
        if call.name.lower() not in SAFE_FUNCTIONS or isinstance(call.parent, exp.Dot):
            return no(f"function not allowed: {call.name}", "sql")
    return {"ok": True, "reason": None, "category": None, "sql": sql}


def _fallback_scan_output(text, sql_result, user, sensitive_values=None):
    return {"safe": True, "findings": [], "redacted_text": text}


def _fallback_k_anonymity_ok(group_size, user):
    return user["role"] == "hr_admin" or group_size >= 5


def _fallback_refusal_message(category, lang):
    return MESSAGES.get(category, MESSAGES["default"])[lang == "en"]


class _Closed(Exception):
    pass


def _closed(*_):
    raise _Closed


NAMES = ("check_input", "validate_sql", "scan_output", "k_anonymity_ok", "refusal_message")


def _load():
    """-> (the five functions, state, reason)."""
    required = os.getenv("GUARDRAILS_REQUIRED", "true").strip().lower() != "false"
    wants_fallback = os.getenv("GUARDRAILS_IMPL", "package").strip().lower() == "fallback"
    fallback = {n: globals()[f"_fallback_{n}"] for n in NAMES}
    if wants_fallback and required:
        log.warning("guardrails: GUARDRAILS_IMPL=fallback ignored because GUARDRAILS_REQUIRED is true")
    elif wants_fallback:
        return fallback, "fallback", "GUARDRAILS_IMPL=fallback"
    try:
        package = importlib.import_module("guardrails")
        return {n: getattr(package, n) for n in NAMES}, "yassir", None
    except Exception as exc:
        problem = f"{type(exc).__name__}: {exc}"
        # Only the package itself missing counts as absent. A missing dependency or function is a broken package.
        absent = isinstance(exc, ModuleNotFoundError) and exc.name == "guardrails"
    if absent and not required:
        return fallback, "fallback", problem
    return {n: _closed for n in NAMES}, "fail_closed", problem


_impl, ACTIVE, PROBLEM = _load()
CLOSED_TEXT = " / ".join(MESSAGES["default"])      # both languages: this function does not know the user's


def log_active():
    if ACTIVE == "yassir":
        log.info("guardrails: yassir")
    elif ACTIVE == "fallback":
        log.warning("guardrails: FALLBACK, minimal protection only, never in production (%s)", PROBLEM)
    else:
        log.error("guardrails: FAIL CLOSED, every request is refused (%s)", PROBLEM)


def _failed(name, exc):
    if not isinstance(exc, _Closed):        # the closed state is logged once, at startup
        log.error("guardrail %s failed", name, exc_info=exc)
    return "guardrails unavailable" if isinstance(exc, _Closed) else f"guardrail error: {type(exc).__name__}"


def check_input(message, user, history=None):
    try:
        result = _impl["check_input"](message, user, history)
        result["action"], result["sanitized_message"]       # a malformed answer is a failure too
        return result
    except Exception as exc:
        return {"action": "refuse", "category": "guardrail_error", "reason": _failed("check_input", exc),
                "sanitized_message": ""}


def validate_sql(sql, user):
    try:
        result = _impl["validate_sql"](sql, user)
        result["ok"], result["sql"]
        if not result["ok"] and result.get("category") != "sql":
            result["category"] = "access"       # missing or unknown: no second try (agreed with the guardrails)
        return result
    except Exception as exc:
        return {"ok": False, "reason": _failed("validate_sql", exc), "category": "access", "sql": None}


def sql_hint(reason):
    """What to tell the model about a rejected query: the hint of the package when there is one, else the reason."""
    if ACTIVE == "yassir":
        try:
            return importlib.import_module("guardrails.sql_policy").HINTS.get(reason) or str(reason)
        except Exception:
            pass
    return str(reason)


def scan_output(text, sql_result, user, sensitive_values=None):
    """sensitive_values: by default those of api/sensitive.py, loaded at startup."""
    try:
        if sensitive_values is None:
            from api import sensitive
            sensitive_values = sensitive.values()
        result = _impl["scan_output"](text, sql_result, user, sensitive_values)
        result["safe"], result["redacted_text"]
        return result
    except Exception as exc:
        return {"safe": False, "findings": [_failed("scan_output", exc)], "redacted_text": CLOSED_TEXT}


def k_anonymity_ok(group_size, user):
    try:
        return bool(_impl["k_anonymity_ok"](group_size, user))
    except Exception as exc:
        _failed("k_anonymity_ok", exc)
        return False


def refusal_message(category, lang):
    try:
        return _impl["refusal_message"](category, lang) or _fallback_refusal_message(category, lang)
    except Exception as exc:
        _failed("refusal_message", exc)
        return _fallback_refusal_message(category, lang)
