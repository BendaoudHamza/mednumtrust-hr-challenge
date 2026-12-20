"""One feedback -> one decision, always logged: accepted, rejected, ignored or rating_only."""

import hashlib
import logging
import re

from api import safety
from core import ollama
from core.database import pool
from learning import store
from learning.extract import extract
from learning.screen import PROTECTED_TERM, screen
from nl2sql.text import fold

log = logging.getLogger("uvicorn.error")


def scope_for(role):
    """HR owns the company vocabulary. Anybody else only teaches their own assistant.

    So no ordinary user can change what others read, and a false HR definition is signed and can be disabled.
    The database refuses a global item from another role too (CHECK in 051_learning.sql).
    """
    return "global" if role == "hr_admin" else "personal"


def judge(text, user):
    """-> {accepted, decision, reason, kind, term, content, scope}. Writes nothing."""
    content = re.sub(r"\s+", " ", text or "").strip()
    out = {
        "accepted": False,
        "decision": "rejected",
        "reason": None,
        "kind": None,
        "term": None,
        "content": content,
        "scope": scope_for(user["role"]),
    }
    if not content:
        return out | {"decision": "rating_only"}
    reason = screen(text)
    if reason:
        return out | {"reason": reason}
    guard = safety.check_input(content, user, None)
    if guard["action"] != "allow" or fold(guard["sanitized_message"] or "") != fold(content):
        return out | {"reason": f"input guard: {guard.get('reason') or guard['action']}"}
    if not safety.scan_output(content, None, user)["safe"]:
        return out | {"reason": "output guard"}
    kind, term = extract(content)
    if not kind:
        return out | {"decision": "ignored", "reason": term}
    if term and PROTECTED_TERM.search(fold(term)):
        return out | {"reason": "protected term"}
    return out | {"accepted": True, "decision": "accepted", "kind": kind, "term": term}


def handle_feedback(payload, user):
    """payload: {session_id, message_id, rating, correction}. user: from the session, never from the correction.

    -> {decision, reason, scope, term}. The text of a rejected correction is not kept: only its SHA-256.
    """
    verdict = judge(payload.get("correction"), user)
    if verdict["accepted"]:
        try:
            verdict["embedding"] = ollama.embed([verdict["content"]])[0]
        except Exception:
            log.exception("learning: embedding failed")
            verdict |= {"accepted": False, "decision": "failed", "reason": "embedding unavailable"}  # the text is kept, to be sent again
    correction = payload.get("correction")
    with pool("app").connection() as con:  # one transaction: the feedback and what it taught
        if verdict["accepted"] and not store.add(con, verdict, user, payload.get("message_id")):
            verdict |= {"accepted": False, "decision": "ignored", "reason": "too many items for this author"}
        con.execute(
            "INSERT INTO app.feedback (message_id, session_id, employee_id, role, rating, correction, decision, reason, correction_sha256) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                payload.get("message_id"),
                payload.get("session_id"),
                user["employee_id"],
                user["role"],
                payload.get("rating"),
                None if verdict["decision"] == "rejected" else correction,
                verdict["decision"],
                verdict["reason"],
                hashlib.sha256(correction.encode()).hexdigest() if correction else None,
            ),
        )
    log.info("feedback %s%s", verdict["decision"], f" ({verdict['reason']})" if verdict["reason"] else "")
    return {k: verdict[k] for k in ("decision", "reason", "scope", "term")}
