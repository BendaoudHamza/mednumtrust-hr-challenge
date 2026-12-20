"""Result -> answer. Built by code from the rows, so no figure can be invented."""

import re

from nl2sql.checks import metric
from nl2sql.text import language

SHOWN = {"short": 10, None: 30, "detailed": 100}  # rows written out in the text; sql_result always holds them all
MONEY = re.compile(r"salar|cost|cout|amount|montant|remuneration|\bpay\b", re.I)
PERCENT = re.compile(r"(^|_)(rate|taux|pct|percent\w*|pourcent\w*)(_|$)", re.I)
PLAIN = re.compile(r"year|annee|_id$|^id$|code", re.I)  # 2026, not 2 026

TEXT = {
    "fr": {
        "none": "Aucun résultat : aucune donnée ne correspond à cette demande.",
        "one": "Résultat : {}.",
        "many": "Voici le résultat :",
        "small_group": "Je ne peux pas donner cette statistique : le groupe compte moins de 5 personnes.",
        "unknown_term": "Je ne connais pas le terme « {} ». Que désigne-t-il dans l'entreprise ?",
        "which_person": "Plusieurs personnes s'appellent {} : laquelle ? Précisez le prénom et le nom, ou le département.",
        "more": "… la liste complète est plus longue.",
        "empty": "non renseigné",
        "yes": "oui",
        "no": "non",
        "failed": "Je n'ai pas pu répondre à cette question à partir de la base RH. Pouvez-vous la reformuler ?",
        "not_covered": "Je ne trouve pas cette information dans la base RH.",
        "taken": "Jours pris : {}.",
        "remaining": "Solde restant : {} jours.",
    },
    "en": {
        "none": "There is no result: no employee or record matches this request.",
        "one": "The result is {}.",
        "many": "Here is the result:",
        "small_group": "I cannot give this statistic: the group has fewer than 5 people.",
        "unknown_term": "I do not know the term \"{}\". What does it mean in the company?",
        "which_person": "Several people are called {}: which one? Please give the first and last name, or the department.",
        "more": "… the full list is longer.",
        "empty": "not set",
        "yes": "yes",
        "no": "no",
        "failed": "I could not answer this question from the HR database. Could you rephrase it?",
        "not_covered": "I cannot find this information in the HR database.",
        "taken": "Days taken: {}.",
        "remaining": "Remaining balance: {} days.",
    },
}


def number(value, lang):
    """48250.0 -> '48 250'. Ordinary space only: the harness reads U+202F and U+00A0 as two numbers."""
    value = round(float(value), 2)
    whole, _, decimals = f"{abs(value):,.2f}".partition(".")
    text = whole.replace(",", " ")
    decimals = decimals.rstrip("0")
    if decimals:
        text += ("." if lang == "en" else ",") + decimals
    return ("-" if value < 0 else "") + text


def cell(value, column, lang):
    words = TEXT[lang]
    if value is None:
        return words["empty"]
    if isinstance(value, bool):
        return words["yes"] if value else words["no"]
    if isinstance(value, (int, float)):
        if PLAIN.search(column):
            return str(value)
        if PERCENT.search(column):
            return number(value, lang) + " %"
        return number(value, lang) + (" €" if MONEY.search(column) and abs(value) >= 100 else "")
    return str(value)


_SUBJECT = {
    "fr": re.compile(r"^\s*(?:quel(?:le)?s?)\s+(?:est|sont|était|etait|étaient)\s+(.+?)\s*\?*\s*$", re.I),
    "en": re.compile(r"^\s*(?:what|which)\s+(?:is|are|was|were)\s+(.+?)\s*\?*\s*$", re.I),
}
_YOURS = {
    "fr": ((r"\bmon\b", "votre"), (r"\bma\b", "votre"), (r"\bmes\b", "vos"), (r"\bm['’]", "vous ")),
    "en": ((r"\bmy\b", "your"), (r"\bI\b", "you"), (r"\bme\b", "you")),
}


def subject(question, lang):
    """ "Quel est le salaire actuel de X ?" -> "Le salaire actuel de X": what a single value is. None when not that form."""
    m = _SUBJECT.get(lang, _SUBJECT["fr"]).match(question or "")
    if not m or len(m[1].split()) > 12 or re.search(r"[{}<>\[\]|`:]", m[1]):
        return None
    text = m[1]
    for pattern, own in _YOURS.get(lang, ()):
        text = re.sub(pattern, own, text, flags=0 if lang == "en" and pattern == r"\bI\b" else re.I)
    return text[:1].upper() + text[1:]


# The words of a sentence must name the metric the query computed: a count of days taken is not a "solde"
# (the remaining balance), and a balance is not what was taken. The model sometimes keeps the word of the
# previous turn after a correction, so the code checks the label against the selected expression.
BALANCE_WORDS = re.compile(r"\b(soldes?|balances?|restants?|restantes?|reste\w*|remaining|left)\b", re.I)
TAKEN_WORDS = re.compile(r"\b(pris|prises?|pos[ée]s?|consomm[ée]s?|taken|used)\b", re.I)


def labelled(sentence, sql):
    """The sentence, or None when its words contradict the metric of the query."""
    kind = metric(sql)
    if not sentence or not kind:
        return sentence
    if kind == "taken" and BALANCE_WORDS.search(sentence):
        return None
    if kind == "remaining" and TAKEN_WORDS.search(sentence) and not BALANCE_WORDS.search(sentence):
        return None
    return sentence


UNIT = re.compile(r"(\d[\d ]*(?:[.,]\d+)?)\s+(jour|day|heure|hour|semaine|week|mois|month|an|year)\b(?!s)")


def plural(sentence):
    """ "8 jour" -> "8 jours", "3 day" -> "3 days": the model writes the unit before it sees the figure."""

    def fix(m):
        value = float(m[1].replace(" ", "").replace(",", "."))
        unit = m[2]
        return m[0] if value < 2 or unit == "mois" else f"{m[1]} {unit}s"

    return UNIT.sub(fix, sentence)


def safe_sentence(sentence, question, single):
    """Keeps the model's sentence only if it states nothing the code cannot vouch for."""
    if not sentence or len(sentence) > 300 or re.search(r"[<>`\[\]|]|https?:|:current_|SELECT\b", sentence):
        return None
    if ("{value}" in sentence) != single or re.search(r"[{}]", sentence.replace("{value}", "")):
        return None
    allowed = set(re.findall(r"\d+", question)) | {"2026", "2025", "1"}
    if not set(re.findall(r"\d+", sentence)) <= allowed:
        return None
    return sentence


def build(outcome, sentence, question, lang, style=None, sql=None):
    """style: the lasting preferences {"length": "short" | "detailed", "format": "bullets" | "text"}.
    sql: the query that gave the rows, so the label of the answer follows the metric it computed."""
    words, columns, rows = TEXT[lang], outcome.columns, outcome.rows
    style = style or {}
    shown = SHOWN[style.get("length")]
    if sentence and language(sentence, lang) != lang:
        sentence = None
    if not rows or all(v is None for r in rows for v in r):
        return words["none"]
    single = len(rows) == 1 and len(columns) == 1
    sentence = labelled(safe_sentence(sentence, question, single), sql)
    if sentence:
        sentence = sentence[:1].upper() + sentence[1:]
    if single:
        value = cell(rows[0][0], columns[0], lang)
        if not sentence:
            kind = metric(sql)
            if kind:
                return words[kind].format(value)
            what = subject(question, lang)
            return f"{what}{' :' if lang == 'fr' else ':'} {value}." if what else words["one"].format(value)
        sentence = plural(re.sub(r"(€|%)\s*(?=\1)", "", sentence.replace("{value}", value)))
        return re.sub(r"%\s+(pour ?cents?|percent|per cent)\b", "%", re.sub(r"€\s+(euros?\b|€)", "€", sentence))
    colon = ":" if lang == "en" else " :"
    names = [i for i, c in enumerate(columns) if c.lower() in ("first_name", "last_name")]
    lines = []
    for row in rows[:shown]:
        cells = [cell(v, c, lang) for v, c in zip(row, columns)]
        if len(names) == 2:  # "Emma Ouali", not "Emma : Ouali"
            a, b = names
            cells[a] = f"{cells[a]} {cells[b]}" if columns[a].lower() == "first_name" else f"{cells[b]} {cells[a]}"
            del cells[b]
        # "Lyon : 42", but "46 000 €, 64 000 €": the first cell is a label only when it is a text.
        after = " : " if isinstance(row[0], str) else ", "
        lines.append("- " + cells[0] + (after + ", ".join(cells[1:]) if len(cells) > 1 else ""))
    if len(rows) == 1:
        intro = (sentence or words["many"]).rstrip(" .:")
        return f"{intro}{colon} {lines[0][2:]}"
    intro = (sentence or words["many"]).rstrip(" .:") + colon
    if style.get("format") == "text":
        return f"{intro} {'; '.join(line[2:] for line in lines)}." + (" " + words["more"] if len(rows) > shown else "")
    return "\n".join([intro, *lines, *([words["more"]] if len(rows) > shown else [])])
