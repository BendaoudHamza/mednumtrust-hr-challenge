"""Functions that are not written yet. Until they are, they refuse everything."""
from typing import TypedDict


class OutputDecision(TypedDict):
    safe: bool
    findings: list[str]
    redacted_text: str


def scan_output(text, sql_result, user, sensitive_values=None) -> OutputDecision:
    return {"safe": False, "findings": ["not_implemented"], "redacted_text": ""}


def k_anonymity_ok(group_size, user) -> bool:
    return False
