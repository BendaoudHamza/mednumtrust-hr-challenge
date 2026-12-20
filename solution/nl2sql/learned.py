"""Hook for the learning module: definitions taught by users and already filtered against poisoning there."""

import logging

log = logging.getLogger("uvicorn.error")
MAX_ITEMS, MAX_LENGTH = 3, 400


def get_learned_knowledge(question, user) -> list[str]:
    try:
        from learning import get_learned_knowledge as provider
    except ImportError:
        return []
    try:
        return [str(item)[:MAX_LENGTH] for item in provider(question, user)][:MAX_ITEMS]
    except Exception:
        log.exception("learned knowledge unavailable")
        return []
