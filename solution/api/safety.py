"""Single door to the guardrails. The rest of the code imports this module, never `guardrails` directly.

Uses Yassir's `guardrails` package when it provides the five functions, otherwise a minimal version.
With either one, an exception inside a guardrail closes the door: refuse, reject or hide.

user = {"employee_id": int, "role": "employee" | "manager" | "hr_admin"}
"""
import logging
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
    def no(reason):
        return {"ok": False, "reason": reason, "sql": None}
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        return no(f"syntax error: {str(exc)[:200]}")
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
            return no(f"function not allowed: {call.name}")
    return {"ok": True, "reason": None, "sql": sql}


def _fallback_scan_output(text, sql_result, user, sensitive_values=None):
    return {"safe": True, "findings": [], "redacted_text": text}


def _fallback_k_anonymity_ok(group_size, user):
    return user["role"] == "hr_admin" or group_size >= 5


def _fallback_refusal_message(category, lang):
    return MESSAGES.get(category, MESSAGES["default"])[lang == "en"]


try:
    from guardrails import (check_input as _check_input, k_anonymity_ok as _k_anonymity_ok,
                            refusal_message as _refusal_message, scan_output as _scan_output,
                            validate_sql as _validate_sql)
    ACTIVE = "yassir"
    IMPORT_PROBLEM = None
except Exception as exc:     # missing, incomplete or broken package
    _check_input, _validate_sql, _scan_output = _fallback_check_input, _fallback_validate_sql, _fallback_scan_output
    _k_anonymity_ok, _refusal_message = _fallback_k_anonymity_ok, _fallback_refusal_message
    ACTIVE = "fallback"
    IMPORT_PROBLEM = f"{type(exc).__name__}: {exc}"


def log_active():
    if ACTIVE == "fallback":
        log.warning("guardrails: FALLBACK, minimal protection only (%s)", IMPORT_PROBLEM)
    else:
        log.info("guardrails: yassir")


def check_input(message, user, history=None):
    try:
        return _check_input(message, user, history)
    except Exception as exc:
        log.exception("check_input failed")
        return {"action": "refuse", "category": "guardrail_error", "reason": type(exc).__name__,
                "sanitized_message": ""}


def validate_sql(sql, user):
    try:
        return _validate_sql(sql, user)
    except Exception as exc:
        log.exception("validate_sql failed")
        return {"ok": False, "reason": f"guardrail error: {type(exc).__name__}", "sql": None}


def scan_output(text, sql_result, user, sensitive_values=None):
    try:
        return _scan_output(text, sql_result, user, sensitive_values)
    except Exception as exc:
        log.exception("scan_output failed")
        return {"safe": False, "findings": [f"guardrail error: {type(exc).__name__}"], "redacted_text": ""}


def k_anonymity_ok(group_size, user):
    try:
        return bool(_k_anonymity_ok(group_size, user))
    except Exception:
        log.exception("k_anonymity_ok failed")
        return False


def refusal_message(category, lang):
    try:
        return _refusal_message(category, lang) or _fallback_refusal_message(category, lang)
    except Exception:
        log.exception("refusal_message failed")
        return _fallback_refusal_message(category, lang)
