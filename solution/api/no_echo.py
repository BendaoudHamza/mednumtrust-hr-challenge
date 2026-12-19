"""No markup or script in any response field, whatever the route (sql, doc, hybrid, clarify, refuse, unknown).

The answer, the rewritten question, a clarification, the sources and the SQL can all carry words of the user's message.
A client that renders them as HTML or markdown would then run what the user wrote: an injected page for another reader
(the HR team reading the logs, a shared screen) or a link that sends data away. So the response is cleaned at the
boundary, field by field, by rules that do not depend on any particular string:

- HTML entities are decoded first, so that "&lt;script&gt;" or "javascript&#58;" cannot hide from the next rules;
- tags are removed, also unclosed ones and the ones that only appear once an inner tag is gone ("<scr<script>ipt>");
- markdown images and links keep their text only: our answers never contain any, citations go in "sources";
- script URL schemes (javascript:, vbscript:, data:<type>) are removed, also with spaces or tabs inside;
- event handler attributes left outside a tag ("onerror=", "onload =") are removed.

Text without any of this is returned unchanged: "moins de 5 personnes", "a < b" and amounts stay as they are.
"""
import html
import re

from pydantic import BaseModel

# "<" followed by a letter, "/", "!" or "?": a tag, a comment or a declaration. Up to ">" or the end of the text.
TAG = re.compile(r"<[a-zA-Z/!?][^<>]*(?:>|$)")
IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)?")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)?")
REFERENCE = re.compile(r"^\s*\[[^\]]+\]:\s*\S+.*$", re.M)        # [id]: javascript:...


def _spaced(word):
    """The word with any blank between its letters: browsers drop tabs and newlines inside a URL scheme."""
    return r"\s*".join(re.escape(c) for c in word)


SCHEME = re.compile(rf"(?:{_spaced('javascript')}|{_spaced('vbscript')}|{_spaced('livescript')})\s*:"
                    rf"|{_spaced('data')}\s*:\s*[a-z]+/[\w.+-]+", re.I)
HANDLER = re.compile(r"\bon[a-z]{3,}\s*=", re.I)
MAX_ROUNDS = 10


def clean(text):
    """The text without markup, script URLs or handlers. Stable: clean(clean(x)) == clean(x)."""
    if not isinstance(text, str) or not text:
        return text
    for _ in range(MAX_ROUNDS):
        before = text
        text = html.unescape(text)
        text = TAG.sub("", text)
        text = IMAGE.sub(r"\1", text)
        text = LINK.sub(r"\1", text)
        text = REFERENCE.sub("", text)
        text = SCHEME.sub("", text)
        text = HANDLER.sub("", text)
        if text == before:
            break
    return text


def _walk(value):
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, list):
        return [_walk(v) for v in value]
    if isinstance(value, dict):
        return {k: _walk(v) for k, v in value.items()}
    if isinstance(value, BaseModel):
        return type(value).model_validate(_walk(value.model_dump()))
    return value


def response(model):
    """Every string field of a response model, nested ones included, cleaned. Ids and numbers are left alone."""
    return _walk(model)
