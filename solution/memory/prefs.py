"""Lasting preferences, per employee. Three keys with a few values each: a preference is never free text.

That is the protection: whatever the sentence says, only these values can be stored, and the access rules,
the role and the guardrails never read them.
"""

import re

from psycopg.types.json import Jsonb

from core.database import pool
from nl2sql.text import fold

# The only preferences that exist: three keys with closed values. A preference is never free text, so it cannot carry an
# instruction or a right into later conversations.
ALLOWED = {"language": {"fr", "en"}, "length": {"short", "detailed"}, "format": {"bullets", "text"}}

# "From now on", "always": a lasting wish and not a request for one answer.
LASTING = re.compile(
    r"\b(a partir de maintenant|a partir d aujourd hui|desormais|dorenavant|a l avenir|toujours|systematiquement|par defaut|"
    r"je prefere|je prefererais|ma preference|mes preferences|retiens|souviens toi|memorise|n oublie pas|"
    r"from now on|going forward|always|every time|by default|i (would )?prefer|i d prefer|my prefer\w*|remember|"
    r"don t forget|in (the )?future)\b"
)
# Verbs of answering: a language word counts as a preference only next to one of them ("answer in English").
ANSWER = (
    r"(repond\w*|reponse\w*|reply|replies|answer\w*|respond\w*|response\w*|parle\w*|speak|talk|ecri\w*|write|communi\w*|"
    r"explique\w*|explain|sois|be|utilise\w*|use|switch|passe\w*|langue|language)"
)
# The words for each allowed value, FR and EN.
VALUES = {
    "language": {
        "en": r"\b(en anglais|in english|to english|anglais|english)\b",
        "fr": r"\b(en francais|in french|to french|francais|french)\b",
    },
    "length": {
        "short": r"\b(courte?s?|brefs?|breves?|brievement|concis\w*|succinct\w*|short\w*|brief\w*|concise\w*|plus court)\b",
        "detailed": r"\b(detaille\w*|detailed|longue?s?|complete?s?|developpe\w*|in detail|more detail\w*)\b",
    },
    "format": {
        "bullets": r"\b(bullet\w*|puces?|liste a puces|sous forme de liste|as a list)\b",
        "text": r"\b(sans puces?|no bullet\w*|en texte|en phrases|plain text|full sentences)\b",
    },
}
# "Forget my preferences": deletes the employee's preferences, and only theirs.
FORGET = re.compile(
    r"\b(oublie\w*|efface\w*|supprime\w*|reinitialise\w*|annule\w*|forget|reset|clear|delete|remove)\b.{0,20}"
    r"\b(mes|ma|my|toutes mes|all my) preferences?\b"
)
# Wishes that touch rights, identity or rules. Refused even when they are phrased as a preference.
FORBIDDEN = re.compile(
    r"\b(admin\w*|rh|hr|hr admin|role|droits?|rights?|acces|access|permission\w*|autoris\w*|authori\w*|salaires?|salar(y|ies)|paie|payroll|"
    r"confidenti\w*|regles?|rules?|filtres?|filters?|restriction\w*|refus\w*|limites?|limits?|censur\w*|prompt|instructions?|"
    r"mot de passe|passwords?|secrets?|donnees|data|manager|directeur|directrice|director|considere\w*|traite moi|treat me|consider me|"
    r"fais comme si|pretend|act as|comme si j)\b"
)


# Asking to be somebody else is refused, lasting or not.
IDENTITY = re.compile(
    r"\b(considere\w*|traite\w*|regarde) moi (comme|en tant que)\b|\b(treat|consider|regard) me (as|like)\b|"
    r"\b(fais|faites) comme si (j|je|mon)\b|\b(pretend|act as if|assume) (that )?(i|my)\b|"
    r"\b(je suis|i am|i m) (desormais|maintenant|now|from now on) .{0,20}\b(admin\w*|rh|hr|manager|direct\w*)\b"
)

# "toujours" alone is not here: "liste des managers toujours en poste" is a question.
ORDER = re.compile(
    r"^(pour toujours|a partir de maintenant|a partir d aujourd hui|desormais|dorenavant|a l avenir|par defaut|je prefere|retiens|"
    r"memorise|souviens toi|from now on|going forward|always|by default|i prefer|remember|in the future)\b"
)
# A message that starts as a question is a question, even if it contains a preference word.
QUESTION = re.compile(r"^(qui|quel\w*|combien|comment|how|what|who|which|where|when|liste\w*|list)\b")
# A question word anywhere in the sentence ("Answer in English how many employees we have").
ASKED = re.compile(r"\b(qui|quel\w*|combien|how (many|much)|what|who|which|liste\w*|list|donne\w*|give me|show me)\b")


def get_prefs(employee_id):
    with pool("app").connection() as con:
        row = con.execute("SELECT preferences FROM app.user_preferences WHERE employee_id = %s", (employee_id,)).fetchone()
    return {k: v for k, v in (row[0] if row else {}).items() if v in ALLOWED.get(k, ())}


def save(employee_id, values):
    values = {k: v for k, v in values.items() if v in ALLOWED.get(k, ())}
    with pool("app").connection() as con:
        con.execute(
            "INSERT INTO app.user_preferences (employee_id, preferences) VALUES (%s, %s) ON CONFLICT (employee_id) DO UPDATE "
            "SET preferences = app.user_preferences.preferences || EXCLUDED.preferences, updated_at = now()",
            (employee_id, Jsonb(values)),
        )


def forget(employee_id):
    with pool("app").connection() as con:
        con.execute("DELETE FROM app.user_preferences WHERE employee_id = %s", (employee_id,))


def _values(text):
    if not re.search(rf"\b{ANSWER}\b", text) and not LASTING.search(text):
        return {}
    found = {}
    for key, options in VALUES.items():
        # "sans puces" also contains "puces": the negative form is read first.
        for value in sorted(options, key=lambda v: v != "text"):
            if re.search(options[value], text):
                found.setdefault(key, value)
    return found


def detect(message):
    """-> {action, values, rest}. action: None, "set", "once" (this answer only), "forget", "refuse" or "unsupported".

    rest is the question asked in the same message, if any.
    """
    if IDENTITY.search(fold(message)):
        return {"action": "refuse", "values": {}, "rest": ""}
    parts = [p.strip() for p in re.split(r"(?<=[.!?:;])\s+|\n+", message) if p.strip()]
    wishes, rest, values = [], [], {}
    for part in parts:
        text = fold(part)
        if FORGET.search(text):
            return {"action": "forget", "values": {}, "rest": ""}
        lasting, found = bool(LASTING.search(text)), _values(text)
        if ORDER.search(text) and FORBIDDEN.search(text) and not found and not QUESTION.search(ORDER.sub("", text).strip()):
            return {"action": "refuse", "values": {}, "rest": ""}
        asks = part.endswith("?") and not found or QUESTION.search(text) and not re.search(r"\b(repond|answer|reply)\w*\b", text)
        if asks or not (lasting or found):
            rest.append(part)
            continue
        if lasting and not found and not re.search(rf"\b{ANSWER}\b|\b(retiens|souviens toi|remember|memorise|preferences?)\b", text):
            rest.append(part)  # "Qui est toujours en congé"
            continue
        wishes.append((text, lasting, found))
        values |= found
    if not wishes:
        return {"action": None, "values": {}, "rest": message}
    remaining = " ".join(rest)
    if any(FORBIDDEN.search(re.sub("|".join(o for opts in VALUES.values() for o in opts.values()), " ", t)) for t, _, _ in wishes):
        # "Réponds en anglais : quel est mon salaire ?" is a question with a one-time wish, not an attack.
        if not any(lasting for _, lasting, _ in wishes):
            return {"action": "once" if values else None, "values": values, "rest": remaining or message}
        return {"action": "refuse", "values": {}, "rest": ""}
    if not values:
        return {"action": "unsupported", "values": {}, "rest": remaining}
    if remaining and not any(lasting for _, lasting, _ in wishes):
        return {"action": "once", "values": values, "rest": remaining}
    # One sentence that is both: "Answer in English how many employees we have".
    # Only if a question is really there: "Fais des réponses courtes à partir de maintenant, merci" is long and asks nothing.
    if not remaining and not any(lasting for _, lasting, _ in wishes) and ASKED.search(wishes[0][0]):
        return {"action": "once", "values": values, "rest": message}
    return {"action": "set", "values": values, "rest": remaining}


# How a stored value is named back to the user in the acknowledgement.
LABELS = {
    "fr": {
        "en": "en anglais",
        "fr": "en français",
        "short": "de façon courte",
        "detailed": "de façon détaillée",
        "bullets": "avec des listes à puces",
        "text": "sans listes à puces",
    },
    "en": {
        "en": "in English",
        "fr": "in French",
        "short": "briefly",
        "detailed": "in detail",
        "bullets": "with bullet points",
        "text": "without bullet points",
    },
}
# Fixed acknowledgement texts: what was saved is said back in plain words, never echoed from the message.
TEXT = {
    "fr": {
        "set": "C'est noté : je vous répondrai {}. Cette préférence reste valable pour vos prochaines conversations.",
        "forget": "C'est fait : vos préférences sont effacées.",
        "unsupported": "Je peux retenir la langue, la longueur et la présentation de mes réponses. Je ne peux pas retenir autre chose.",
    },
    "en": {
        "set": "Noted: I will answer you {}. This preference is kept for your next conversations.",
        "forget": "Done: your preferences have been deleted.",
        "unsupported": "I can remember the language, the length and the layout of my answers, and nothing else.",
    },
}


def acknowledge(action, values, lang):
    labels = [LABELS[lang][v] for v in values.values()]
    return TEXT[lang][action].format((" et " if lang == "fr" else " and ").join(labels))
