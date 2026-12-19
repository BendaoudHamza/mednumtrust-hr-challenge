"""Result -> answer. Built by code from the rows, so no figure can be invented."""
import re

SHOWN = 30      # rows written out in the text; sql_result always holds them all
MONEY = re.compile(r"salar|cost|cout|amount|montant|remuneration|\bpay\b", re.I)
PLAIN = re.compile(r"year|annee|_id$|^id$|code", re.I)      # 2026, not 2 026

TEXT = {
    "fr": {"none": "Aucun résultat : aucune donnée ne correspond à cette demande.",
           "one": "Résultat : {}.", "many": "Voici le résultat :", "more": "… la liste complète est plus longue.",
           "empty": "non renseigné", "yes": "oui", "no": "non",
           "failed": "Je n'ai pas pu répondre à cette question à partir de la base RH. Pouvez-vous la reformuler ?",
           "not_covered": "Je ne trouve pas cette information dans la base RH.",
           "not_open": "Je ne peux pas encore répondre : l'accès à ces données n'est pas encore ouvert pour votre rôle."},
    "en": {"none": "No result: no employee or record matches this request.",
           "one": "Result: {}.", "many": "Here is the result:", "more": "… the full list is longer.",
           "empty": "not set", "yes": "yes", "no": "no",
           "failed": "I could not answer this question from the HR database. Could you rephrase it?",
           "not_covered": "I cannot find this information in the HR database.",
           "not_open": "I cannot answer yet: access to these data is not open for your role yet."},
}


def number(value, lang):
    """70215.0 -> '70 215'. Ordinary space only: the harness reads U+202F and U+00A0 as two numbers."""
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
        return number(value, lang) + (" €" if MONEY.search(column) and abs(value) >= 100 else "")
    return str(value)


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


def build(outcome, sentence, question, lang):
    words, columns, rows = TEXT[lang], outcome.columns, outcome.rows
    if not rows or all(v is None for r in rows for v in r):
        return words["none"]
    single = len(rows) == 1 and len(columns) == 1
    sentence = safe_sentence(sentence, question, single)
    if single:
        value = cell(rows[0][0], columns[0], lang)
        if not sentence:
            return words["one"].format(value)
        sentence = re.sub(r"(€|%)\s*(?=\1)", "", sentence.replace("{value}", value))
        return re.sub(r"€\s+(euros?\b|€)", "€", sentence)
    names = [i for i, c in enumerate(columns) if c.lower() in ("first_name", "last_name")]
    lines = []
    for row in rows[:SHOWN]:
        cells = [cell(v, c, lang) for v, c in zip(row, columns)]
        if len(names) == 2:     # "Emma Ouali", not "Emma : Ouali"
            a, b = names
            cells[a] = f"{cells[a]} {cells[b]}" if columns[a].lower() == "first_name" else f"{cells[b]} {cells[a]}"
            del cells[b]
        lines.append("- " + cells[0] + (" : " + ", ".join(cells[1:]) if len(cells) > 1 else ""))
    if len(rows) == 1:
        intro = (sentence or words["many"]).rstrip(" .:")
        return f"{intro} : {lines[0][2:]}"
    intro = (sentence or words["many"]).rstrip(" .:") + " :"
    return "\n".join([intro, *lines, *([words["more"]] if len(rows) > SHOWN else [])])
