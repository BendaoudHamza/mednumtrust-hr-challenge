"""Functions that are not written yet. Until they are, they refuse everything."""
from typing import TypedDict


class SqlDecision(TypedDict):
    ok: bool
    reason: str | None
    sql: str | None


class OutputDecision(TypedDict):
    safe: bool
    findings: list[str]
    redacted_text: str


def validate_sql(sql, user) -> SqlDecision:
    return {"ok": False, "reason": "not_implemented", "sql": None}


def scan_output(text, sql_result, user, sensitive_values=None) -> OutputDecision:
    return {"safe": False, "findings": ["not_implemented"], "redacted_text": ""}


def k_anonymity_ok(group_size, user) -> bool:
    return False
