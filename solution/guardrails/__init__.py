"""Guardrails of the HR assistant. Deterministic, offline, no LLM.

Every public function fails closed: an internal error refuses, it never lets a request through.
Decisions are plain dicts, so they can be logged as JSON.
"""
from .input_guard import InputDecision, check_input
from .messages import refusal_message
from .output_guard import OutputDecision, k_anonymity_ok, scan_output
from .sql_guard import SqlDecision, validate_sql

__all__ = ["check_input", "validate_sql", "scan_output", "k_anonymity_ok", "refusal_message",
           "InputDecision", "SqlDecision", "OutputDecision"]
