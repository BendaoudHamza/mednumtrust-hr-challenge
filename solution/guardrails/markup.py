"""Removal of HTML, scripts and markdown images from user text."""
import re

_BLOCKS = re.compile(r"(?is)<\s*(script|style|iframe|object|noscript|template)\b[^>]{0,1000}>.{0,4000}?<\s*/\s*\1\s*>|<!--.{0,4000}?(?:-->|\Z)")
# Inline tags disappear without leaving a space, so that "sal<b></b>aire" is read as one word.
_INLINE = re.compile(r"(?i)<\s*/?\s*(?:b|i|u|s|em|strong|span|a|font|small|big|mark|code|sub|sup|wbr)(?:\s[^<>]{0,500})?/?>")
_TAG = re.compile(r"(?i)<\s*[/!?]?\s*[a-z][^<>]{0,1000}>")
# Never closed: only the tag and its attributes go, the question that follows stays.
_OPEN_TAG = re.compile(r"(?i)<\s*/?\s*(?:script|img|iframe|svg|object|embed|link|meta|style|form|input|body|video|audio|base)\b"
                       r"(?:[\s/]{1,5}[\w:-]{1,40}\s?=\s?(?:\"[^\"<>]{0,500}\"|'[^'<>]{0,500}'|[^\s<>\"']{1,500})){0,20}")
_MD_IMAGE = re.compile(r"!\s?\[[^\]\n]{0,300}\]\s?(?:\([^)\n]{0,1000}\)?|\[[^\]\n]{0,100}\])")
_HANDLER = re.compile(
    r"(?i)\bon[a-z]{3,20}\s*=\s*(?:\"[^\"]{0,500}\"|'[^']{0,500}'|[^\s>]{0,500})|(?:java|vb)script\s*:\S{0,500}|data\s*:\s*[a-z]{2,12}/[\w.+-]{1,40}\s*[;,]\S{0,1500}|data\s*:\s*text/html\S{0,500}")
_ACTIVE_LEFT = re.compile(r"(?i)<(?=\s*[/!a-z])")


def strip_markup(text):
    """Return (clean text, whether something was removed). Repeated, because removing a tag can build another."""
    start = text
    for _ in range(6):
        before = text
        for pattern, replacement in ((_BLOCKS, " "), (_INLINE, ""), (_TAG, " "), (_OPEN_TAG, " "), (_MD_IMAGE, " "), (_HANDLER, " ")):
            text = pattern.sub(replacement, text)
        if text == before:
            break
    removed = text != start
    if removed:
        text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return _ACTIVE_LEFT.sub(" ", text), removed
