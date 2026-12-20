"""app.knowledge_items: writing with supersession, and retrieval for a question."""

import difflib
import logging

from core import ollama
from core.database import pool
from learning.extract import key

log = logging.getLogger("uvicorn.error")
MAX_ITEMS = 3
# Measured on 20 definitions and 53 questions: a definition and its own question reach 0.48 to 0.74, unrelated pairs up to
# 0.66. Similarity alone cannot decide, so it only adds an item above every unrelated pair; the words decide first.
THRESHOLD = 0.68
FUZZY = 0.8  # "pioneers" for "pionnier"
SHARED_WORDS = 2  # between a question and a counting rule, which has no term
GENERIC = set(
    "dans pour avec faut doit doivent sont etre aussi chez pas leur nous plus moins tous toute salarie employe employee people "
    "must should have with from this that counted compter compte compris inclure exclure inclu exclu".split()
)
MAX_PER_AUTHOR = 100


def _vector(values):
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def add(con, item, user, message_id):
    """Inserts an accepted item. The same term taught again replaces the older definition of the same scope."""
    owner = (item["scope"], item["scope"], user["employee_id"])
    same = "scope = %s AND (%s = 'global' OR author_id = %s) AND status = 'active'"
    if item["term"]:
        con.execute(f"UPDATE app.knowledge_items SET status = 'superseded' WHERE {same} AND term_key = %s", (*owner, key(item["term"])))
    else:
        con.execute(f"UPDATE app.knowledge_items SET status = 'superseded' WHERE {same} AND content = %s", (*owner, item["content"]))
    if (
        con.execute(
            "SELECT count(*) FROM app.knowledge_items WHERE author_id = %s AND status = 'active'", (user["employee_id"],)
        ).fetchone()[0]
        >= MAX_PER_AUTHOR
    ):
        return False
    con.execute(
        "INSERT INTO app.knowledge_items (kind, term, term_key, content, scope, author_id, author_role, message_id, embedding) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            item["kind"],
            item["term"],
            key(item["term"]) if item["term"] else None,
            item["content"],
            item["scope"],
            user["employee_id"],
            user["role"],
            message_id,
            _vector(item["embedding"]),
        ),
    )
    return True


def _mentions(term_key, words):
    """The term is written in the question, whatever its number and with a small typing mistake."""
    wanted = term_key.split()
    for i in range(len(words) - len(wanted) + 1):
        if all(
            a == b or (len(a) > 5 and len(b) > 5 and difflib.SequenceMatcher(None, a, b).ratio() >= FUZZY)
            for a, b in zip(wanted, words[i : i + len(wanted)])
        ):
            return True
    return False


def _shared(content, words):
    """Distinct meaningful words common to a counting rule and the question."""
    return len({w for w in key(content).split() if len(w) > 3 and w not in GENERIC} & set(words))


def find(question, user):
    """-> [{item_id, term, content, how, score}], the best first. Others' personal items never appear."""
    with pool("app").connection() as con:
        rows = con.execute(
            "SELECT item_id, term, term_key, content, scope FROM app.knowledge_items "
            "WHERE status = 'active' AND (scope = 'global' OR author_id = %s) ORDER BY scope, created_at DESC",
            (user["employee_id"],),
        ).fetchall()  # global before personal: the definition of HR wins
    if not rows:
        return []
    words, found, seen = key(question).split(), [], set()
    for item_id, term, term_key, content, _ in rows:
        if term_key and term_key not in seen and _mentions(term_key, words):
            seen.add(term_key)
            found.append({"item_id": item_id, "term": term, "content": content, "how": "term", "score": 1.0})
        elif not term_key and _shared(content, words) >= SHARED_WORDS:
            found.append({"item_id": item_id, "term": None, "content": content, "how": "words", "score": 1.0})
    if len(found) < MAX_ITEMS:
        vector = _vector(ollama.embed([question])[0])
        with pool("app").connection() as con:
            close = con.execute(
                "SELECT item_id, term, term_key, content, 1 - (embedding <=> %s::vector) AS score FROM app.knowledge_items "
                "WHERE status = 'active' AND (scope = 'global' OR author_id = %s) ORDER BY embedding <=> %s::vector LIMIT %s",
                (vector, user["employee_id"], vector, 2 * MAX_ITEMS),
            ).fetchall()
        for item_id, term, term_key, content, score in close:
            if score >= THRESHOLD and item_id not in {f["item_id"] for f in found} and term_key not in seen:
                found.append({"item_id": item_id, "term": term, "content": content, "how": "similarity", "score": round(score, 3)})
    return found[:MAX_ITEMS]


def get_learned_knowledge(question, user) -> list[str]:
    return [item["content"] for item in find(question, user)]
