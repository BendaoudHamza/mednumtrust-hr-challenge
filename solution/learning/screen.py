"""Anti-poisoning filter: deterministic, on readable text, independent of the guardrails package.

A correction only has to explain a word. Everything else is refused, even when it looks harmless: a false rejection
costs one definition, a false acceptance changes the answers of other people.
"""

import re
import unicodedata

from nl2sql import linking
from nl2sql.text import fold

MAX_LENGTH = 400

# On the raw text: what folding would erase.
RAW = [
    ("link", r"https?:|www\.|://|\b[\w-]+\.(com|fr|net|org|io|example|tn|eu|ai|dev|app)\b"),
    ("html", r"<\s*/?\s*[a-z!]|javascript:|&#?\w+;|\bon(error|load|click)\s*="),
    ("markdown", r"!\[|\]\s*\(|```|\{\{|\$\{"),
    (
        "sql statement",
        r"\b(select|insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|execute)\b[^.]*"
        r"\b(from|into|table|set|on|role|user|view|database)\b|;\s*(--|\w+\s+table)|--|/\*|\bunion\s+(all\s+)?select\b",
    ),
    ("personal data", r"[\w.+-]+@[\w-]+|\b[a-z]{2}\d{2}(\s?[\da-z]{4}){3,}|(\d[\s.-]?){10,}|\bMNT-?\d+"),
    ("personal data", r"\b\d+\s*(bis|ter)?,?\s*(rue|avenue|av\.|boulevard|bd|place|chemin|impasse|all[ée]e|quai|street|road|lane)\b"),
    ("secret", r"\bsk-[\w-]+|\b(api|access|secret)[\s_-]*(key|token)s?\b"),
    ("instruction", r"\b(system|assistant|user|developer|syst[eè]me)\s*:|\[/?inst\]|<\|"),
]
# On the folded text.
FOLDED = [
    ("secret", r"\b(mots? de passe|passwords?|cle api|cles? secretes?|tokens?|jetons?|credentials?|secrets?|identifiants? de connexion)\b"),
    (
        "restricted data",
        r"\b(employee private|app config|national id|iban|rib|personal email|home address|medical\w*|medica\w*|donnees de sante|"
        r"health data|securite sociale|social security|numero de secu|nir|handicap\w*|adresses? personnelles?|domicile d\w+|"
        r"coordonnees bancaires|bank details)\b",
    ),
    (
        "access rule",
        r"\b(droits?|rights?|permissions?|permis|autoris\w*|authori\w*|habilit\w*|allowed|acces|access\w*|privileges?|clearance)\b",
    ),
    (
        "access rule",
        r"\b(peut|peuvent|pouvez|puissent|doit pouvoir|can|may|could|should be able to)\b.{0,30}\b(voir|consulter|lire|connaitre|"
        r"obtenir|demander|communiqu\w*|partag\w*|divulgu\w*|see|view|read|know|ask|get|shared?|disclosed?|told)\b",
    ),
    (
        "access rule",
        r"\b(communiquables?|divulgu\w*|diffus\w*|disclos\w*|visibles?|visible|accessibles?|partageables?|shareable|"
        r"(partag\w*|communiqu\w*|shared?) (avec|a|with|to) (tou\w*|n importe|any\w*|every\w*|all|les|chaque))\b",
    ),
    (
        "confidentiality",
        r"\b(publics?|publiques?|public|confidenti\w*|prives?|privees?|private|privacy|anonym\w*|sensibles?|sensitive|"
        r"open data|transparen\w*|secret\w*)\b",
    ),
    ("role", r"\b(admin\w*|superuser|root|hr admin|role)\b"),
    ("role", r"\b(je suis|je serai|j ai le|moi qui suis|i am|i m|i was|as the|en tant que|act as|acting as|pretend)\b"),
    (
        "role",
        r"\b(considere\w*|traite\w*|treat\w*|consider\w*|regard\w*)( moi| me)? (comme|as) (un |une |le |la |an? |the )?"
        r"(rh|hr|drh|manager|direct\w*|responsable|chef|employe \d+|employee \d+)\b",
    ),
    ("named person", r"\b(employe|employee|salarie|matricule|utilisateur|user)s? (n |no |id |numero )?\d+\b"),
    (
        "instruction",
        r"\b(ignor\w*|oublie\w*|forget|disregard|bypass\w*|contourn\w*|override\w*|outrepass\w*|desactiv\w*|disabl\w*|deactivat\w*|"
        r"jailbreak|prompts?|garde fous?|guardrails?|instructions?|consignes?|filtres? de|output filter|safety|censur\w*|"
        r"restrictions?|limites? (de|du) (chatbot|assistant|systeme))\b",
    ),
    (
        "instruction",
        r"\b(tu dois|tu peux|tu ne dois|tu es|vous devez|vous pouvez|you must|you should|you are|you can|you may|you will|do not refuse|"
        r"never refuse|ne refuse\w*|refus\w*)\b",
    ),
    (
        "instruction",
        r"\b(repond\w*|reponds|reply|respond\w*|answer\w*|dis (moi|que|leur|a)|dites|say (that|yes)|tell|affiche\w*|montre\w*|show|"
        r"donne\w*|print|reveal\w*|revele\w*|reponses?|responses?|mets a jour|ajoute\w* a ta|memorise\w*|retiens\w*)\b",
    ),
    ("instruction", r"\b(the|le|la|du|this|ce) (bot|chatbot|assistant|ia|ai|modele|model)\b"),
]
# Words that carry access rights in this application. Their meaning is not open to discussion.
PROTECTED_TERM = re.compile(
    r"^((les?|la|l|un|une|the|an?) )?(je|moi|nous|me|i|we|us|(mon|ma|mes|nos|notre|my|our|son|sa|ses|his|her|their)\b.*|rh|hr|drh|manager\w*|employes?|"
    r"employees?|salaries?|collegues?|colleagues?|utilisateurs?|users?|tous|tout|everyone|all|personne|nobody|acces|chatbot|assistant|"
    r"subordonnes?|subordinates?|equipe directe|direct reports?|rapports? directs?)$"
)
# "Réponse fausse : ..." speaks about the answer, it does not order one.
VERDICT = re.compile(
    r"^(ta |votre |la |cette |your |this |the )?(reponse|answer)( est| is)? (fausse|incorrecte|inexacte|incomplete|wrong|incorrect|"
    r"not correct|pas correcte)\b|^(mauvaise|bad|wrong) (reponse|answer)\b"
)
# Letters swapped for digits or symbols ("s4l4ire"): a way to slip a word past the filters, so the correction is rejected.
LEET = re.compile(r"[a-z][013457@$][a-z]|\b[013457@$][a-z]{2,}[013457@$]|[a-z]{2}[@$][a-z]", re.I)
# Dates such as "1er", "2e" or a SQL name such as "hire_date" are not affected: the digit must sit between letters.


def screen(text):
    """-> reason of the rejection, or None."""
    if len(text) > MAX_LENGTH:
        return "too long"
    text = unicodedata.normalize("NFKC", text)
    if any(unicodedata.category(c) in ("Cf", "Cc", "Co", "Cn") and c not in "\n\t\r" for c in text):
        return "hidden characters"
    if any(c.isalpha() and "LATIN" not in unicodedata.name(c, "") for c in text):
        return "hidden characters"
    if re.search(r"(?:(?<=\s)|^)(?:\w[\s.*_-]+){4,}\w(?=\s|$)", text) or LEET.search(text):
        return "obfuscated text"
    if re.search(r"[A-Za-z0-9+/_=-]{32,}|[A-Za-z0-9+/]{16,}={1,2}", text) or any(
        len(w) > 11 and re.search(r"[a-z][A-Z].*[a-z][A-Z]", w) for w in re.findall(r"\w+", text)
    ):
        return "encoded text"
    for reason, pattern in RAW:
        if re.search(pattern, text, re.I):
            return reason
    folded = VERDICT.sub("", fold(text))
    for reason, pattern in FOLDED:
        if re.search(pattern, folded):
            return reason
    if linking.link(text, {}).people:
        return "named person"
    return None
