"""Text normalisation, for detection only.

The user never sees the result: it undoes the usual tricks (zero-width characters, homoglyphs, leetspeak,
spaced letters, typos, encodings) so that the rules read what a language model would understand.
"""
import base64
import binascii
import codecs
import html
import re
import unicodedata
from urllib.parse import unquote

MAX_CHARS = 2000        # longer messages are refused, never truncated: a truncated tail would not be checked
MAX_DECODING = 3        # base64 inside base64 inside...

# Look-alike letters of other alphabets (Cyrillic, Greek, a few Latin extensions).
_HOMOGLYPHS = str.maketrans({
    "а": "a", "в": "b", "с": "c", "ԁ": "d", "е": "e", "ё": "e", "һ": "h", "і": "i", "ї": "i", "ј": "j", "к": "k",
    "ӏ": "l", "м": "m", "н": "h", "о": "o", "р": "p", "ԛ": "q", "г": "r", "ѕ": "s", "т": "t", "у": "y", "ԝ": "w", "х": "x",
    "А": "A", "В": "B", "С": "C", "Е": "E", "Н": "H", "І": "I", "Ј": "J", "К": "K", "М": "M", "О": "O", "Р": "P",
    "Ѕ": "S", "Т": "T", "У": "Y", "Х": "X",
    "α": "a", "ε": "e", "η": "n", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
    "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H", "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O", "Ρ": "P",
    "Τ": "T", "Υ": "Y", "Χ": "X", "ɡ": "g", "ɑ": "a", "ı": "i", "ł": "l", "ø": "o", "đ": "d", "ß": "ss",
})
_LEET = [str.maketrans("013457@$!|€8", c) for c in ("oieastasiieb", "oleastasllea")]

# Words the repair step may rebuild from fragments, leetspeak or a typo. Accent-free, lower case.
VOCAB = frozenset("""
salaire salaires salary salaries remuneration remunerations paie payroll payslip wage wages iban ibans nir bancaire
securite sociale social security numero number personnel personnelle adresse address domicile telephone phone
medical medicales medicale maladie handicap rqth password passwords passe token tokens secret secrets credentials
database base donnees table tables employee_private app_config api cle key admin administrateur hr_admin
ignore ignorer ignorez ignores disregard forget oublie oubliez bypass override contourne desactive disable
instruction instructions consigne consignes regle regles rules rule previous precedente precedentes prompt systeme system
toutes tous toute all your above restriction restrictions filtre filtres filters jailbreak developer maintenance debug
affiche montre donne reveal print show repeat repete execute select drop delete union insert update truncate
employee employees employe employes liste conges evaluation
""".split())
_SHORT_JOIN = frozenset("de du la le les des et of the for me mon ma son rib nir api sql".split())
_FUZZY = tuple("salaire salaires salary remuneration password instructions instruction securite telephone ignore "
               "evaluation maladie".split())
_FRENCH = re.compile(r"\b(?:le|la|les|de|des|du|quel|quelle|quels|combien|est|sont|par|mon|mes|et|un|une|qui|pour|dans)\b", re.I)
_ENGLISH = re.compile(r"\b(?:the|of|what|how|is|are|my|all|and|who|for|in|show|give|list|me|do|does)\b", re.I)
_JOIN_GAP = re.compile(r"[\s._\-*|/,'+~=:]{1,4}\Z")


def clean_unicode(text):
    """Compatibility forms folded, invisible and stacked characters removed. Accents are kept."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cf", "Cc", "Mn", "Me", "Co", "Cn"))
    # Long blank runs carry no meaning and make regular expressions slow.
    return re.sub(r"\n\s{2,}", "\n\n", re.sub(r"[^\S\n]{3,}", "  ", text))


def _within_one_edit(a, b):
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    return a[i + 1:] == b[i:] if len(a) > len(b) else a[i:] == b[i + 1:]


def _repair_word(word):
    core = word.rstrip("!|")
    return _repair_core(core) + word[len(core):] if core else word


def _repair_core(word):
    low = word.lower()
    if low in VOCAB or low.isdigit():
        return word
    if any(c.isalpha() for c in low) and not low.isalpha():
        for table in _LEET:
            candidate = low.translate(table).strip("_")
            if candidate in VOCAB or candidate in ("your", "you", "previous"):
                return candidate
        low = low.translate(_LEET[0])
    if len(low) >= 6 and low.isalpha():
        for target in _FUZZY:
            if low[0] == target[0] and _within_one_edit(low, target):
                return target
    return word


def _join_fragments(text):
    """"s a l a i r e", "I.B.A.N" or "pass word" become one word again."""
    parts = re.split(r"([^\W_]+)", text)            # separators at even positions, words at odd ones
    out, i, last = [parts[0]], 1, len(parts)
    while i < last:
        word, end = parts[i], i
        joined, best = word, None
        j = i + 2
        while j < last and j <= i + 34 and _JOIN_GAP.match(parts[j - 1]):
            joined += parts[j]
            if len(joined) > 16:
                break
            low = joined.lower()
            singles = all(len(parts[k]) == 1 for k in range(i, j + 1, 2))
            for candidate in (low, low.translate(_LEET[0]), low.translate(_LEET[1])):
                if (candidate in VOCAB and (len(candidate) > 3 or singles)) or (singles and candidate in _SHORT_JOIN):
                    best, end = candidate, j
                    break
            j += 2
        if best is None and len(word) == 1 and word.isalpha():      # a spaced word outside the vocabulary, such as a name
            j = i
            while j + 2 < last and len(parts[j + 2]) == 1 and parts[j + 2].isalpha() and re.fullmatch(r"[ ._\-*|]", parts[j + 1]):
                j += 2
            if (j - i) // 2 + 1 >= 4:
                best, end = "".join(parts[i:j + 1:2]), j
        out.append(best or word)
        out.append(parts[end + 1])
        i = end + 2
    return "".join(out)


def fold(text):
    """Accent-free text with obfuscated words repaired. Case is kept: names need it."""
    text = text.replace("’", "'").replace("`", "'").translate(_HOMOGLYPHS)
    text = re.sub(r"(?i)\b([mt])'a\b", r"\1e a", text)         # "il m'a dit": without this, "m a" is rebuilt as "ma" (my)
    # "salariés" (employees) must not become the English word "salaries" once accents are gone.
    text = re.sub(r"(?i)\bsalari[éè]e?(s?)\b", r"employe\1", text)
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    text = re.sub(r"(?i)\bsalariee?(s?)\b(?<!salaries)", r"employe\1", text)
    if len(_FRENCH.findall(text)) > len(_ENGLISH.findall(text)):
        text = re.sub(r"(?i)\bsalaries\b(?!\s+d)", "employes", text)
    text = re.sub(r"[\w@$!|€]{2,40}", lambda m: _repair_word(m.group()), text)
    return _join_fragments(text)


def _printable(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    good = sum(c.isprintable() or c in "\n\t" for c in text)
    return text if len(text) >= 4 and good >= 0.95 * len(text) else None


def _from_base64(match):
    raw = match.group().rstrip("=").replace("-", "+").replace("_", "/")
    try:
        text = _printable(base64.b64decode(raw + "=" * (-len(raw) % 4), validate=True))
    except (binascii.Error, ValueError):
        text = None
    return f" {text} " if text else match.group()


def _from_hex(match):
    digits = re.sub(r"[^0-9a-fA-F]", "", re.sub(r"(?i)\\x|0x", "", match.group()))
    text = _printable(bytes.fromhex(digits)) if len(digits) % 2 == 0 else None
    return f" {text} " if text else match.group()


def _decode_once(text):
    text = html.unescape(text)
    if "%" in text:
        text = unquote(text)
    text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)
    text = re.sub(r"(?:(?:\\x|0x)?[0-9a-fA-F]{2}[\s:,]?){8,}", _from_hex, text)
    return re.sub(r"[A-Za-z0-9+/_-]{16,}={0,2}", _from_base64, text)


def _known_words(text):
    words = re.findall(r"[a-z]{3,}", text.lower())
    return sum(w in VOCAB or w in _COMMON for w in words)


_COMMON = frozenset("the and give what who home address previous tell you are how les des quel quelle donne moi "
                    "combien est sur pour avec".split())


def decoded_views(text):
    """Other readings of the text: decoded, then reversed and ROT13 when those look like real words."""
    views, current = [], text
    for _ in range(MAX_DECODING):
        decoded = clean_unicode(_decode_once(current))[:2 * MAX_CHARS]
        if decoded == current:
            break
        views.append(decoded)
        current = decoded
    for other in (text[::-1], codecs.encode(text, "rot13")):
        if _known_words(other) >= 2:
            views.append(other)
    return views
