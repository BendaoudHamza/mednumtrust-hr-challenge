"""Links words of the question to exact database values, so that the model does not have to guess them."""

import re
import time
from dataclasses import dataclass, field

from core.database import reader
from nl2sql.text import fold

_cache = {"at": 0.0, "data": None}
TTL = 600  # seconds


@dataclass
class Links:
    hints: list[str] = field(default_factory=list)
    people: list[int] = field(default_factory=list)  # employees named in the question
    names: list[str] = field(default_factory=list)  # values to remove from the main clause
    ambiguous: str | None = None  # a name that several employees have: ask which one


def _compact(text):
    return fold(text).replace(" ", "")


def _quote(value):
    return "'" + value.replace("'", "''") + "'"


def _nickname(code, nicknames, question, folded):
    """R16, whatever the article: "la data", "au support", "l'équipe data", "the sales team"."""
    for nick in (n for n, c in nicknames.items() if c == code):
        word = nick.split()[-1]
        if word == "it" and not re.search(r"\bIT\b", question):
            continue  # the English pronoun
        if re.search(
            rf" (la|le|les|l|au|aux|du|de|des|en|chez|in|equipe|departement|service) {word} "
            rf"| {word} (team|department) ",
            folded,
        ):
            return word
    return None


def _directory():
    """Directory data only: open to every role (business_rules.md:26)."""
    if _cache["data"] is None or time.monotonic() - _cache["at"] > TTL:
        with reader(0, "employee") as con:  # directory columns only
            _cache["data"] = {
                "people": con.execute("SELECT employee_id, employee_code, first_name, last_name FROM employees").fetchall(),
                "departments": con.execute("SELECT code, name FROM departments").fetchall(),
                "sites": con.execute("SELECT name, city FROM sites").fetchall(),
                "titles": [r[0] for r in con.execute("SELECT DISTINCT title FROM job_positions")],
                "trainings": [r[0] for r in con.execute("SELECT title FROM trainings")],
            }
            _cache["at"] = time.monotonic()
    return _cache["data"]


# A company word used as a noun: "combien de Pionniers", "list the Nomads". Places and people come after "à", "in", "de".
NOUN = re.compile(
    r"(?i:combien (?:y a-t-il |avons-nous |avez-vous )?(?:de |d')|(?:nombre|liste|effectif) (?:de |des |d'|de nos )|\b(?:les|des|nos|quels|quelles|"
    r"how many|the|our|list) )(?:[«\"“]\s*(?P<quoted>[^»\"”]{3,40}?)\s*[»\"”]|(?P<plain>[A-ZÉÈÀÎÔ][a-zà-ÿ]{3,}s?)\b(?! [A-ZÉÈÀÎÔ]))"
)


def unknown_term(question, known, learned):
    """The company word that nothing explains, or None. Guessing its meaning would give a wrong figure with confidence.

    known: folded text of the whole knowledge base. Only words written as names (capital letter or quotes) are considered.
    """
    data = _directory()
    vocabulary = " ".join(
        [
            known,
            fold(" ".join(learned)),
            *(fold(" ".join(map(str, r[1:]))) for r in data["people"]),
            *(fold(" ".join(r)) for r in data["departments"] + data["sites"]),
            *map(fold, data["titles"] + data["trainings"]),
        ]
    )
    for match in NOUN.finditer(question):
        term = match["quoted"] or match["plain"]
        if any(w.rstrip("s") not in vocabulary for w in fold(term).split() if len(w) > 3):
            return term
    return None


# A civility title is never a first name: "M. Fournier" names someone called Fournier.
TITLE = re.compile(
    r"\b(?:M|Mme|Mmes|Mlle|Mlles|MM|Dr|Pr|Mr|Mrs|Ms|Mx|Monsieur|Madame|Mademoiselle|Docteur|Doctor|Professeur)\b\.?\s+"
    r"(?=[A-ZÀ-Ý])"
)
# A word with a capital: possibly a first or last name ("l'e-mail de Fournier", "Camille est-elle en congé ?").
CAPITALIZED = re.compile(r"\b([A-ZÀ-Ý][a-zà-ÿ'-]{2,})")


def _single_names(question, data, links):
    """A first or last name alone. One employee: linked as with a full name. Several: links.ambiguous (ask which)."""
    after_title = {m.end() for m in TITLE.finditer(question)}
    for match in CAPITALIZED.finditer(question):
        before = question[: match.start()].rstrip()
        # The first word of a sentence has a capital anyway: a name only when a title comes before it.
        if match.start() not in after_title and (not before or before.endswith((".", "!", "?", ":"))):
            continue
        key = _compact(match.group(1))
        found = [p for p in data["people"] if _compact(p[3]) == key] or [p for p in data["people"] if _compact(p[2]) == key]
        if len(found) > 1:
            links.ambiguous = match.group(1)
            return
        for employee_id, code, first, last in found:
            if employee_id not in links.people:
                links.people.append(employee_id)
                links.names += [f"{first} {last}"]
                links.hints.append(f"{first} {last} ({code}): first_name = {_quote(first)} AND last_name = {_quote(last)}")


def link(question, nicknames):
    data, links = _directory(), Links()
    titled = question
    question = TITLE.sub("", question)
    folded = f" {fold(question)} "
    words = folded.split()
    # "Ben Ali", "Benali" and "ben-ali" are the same to a reader: compare without spaces.
    runs = {"".join(words[i : i + n]) for i in range(len(words)) for n in range(1, 6)}

    for employee_id, code, first, last in data["people"]:
        full = {_compact(first + last), _compact(last + first)}
        if full & runs or re.search(rf"\b{code}\b", question, re.I):
            links.people.append(employee_id)
            links.names += [f"{first} {last}"]
            links.hints.append(f"{first} {last} ({code}): first_name = {_quote(first)} AND last_name = {_quote(last)}")
    if not links.people:
        _single_names(titled, data, links)
    for code, name in data["departments"]:
        nick = _nickname(code, nicknames, question, folded)
        if nick or f" {fold(name)} " in folded:
            links.names.append(nick or name)
            links.hints.append(f"\"{nick or name}\": departments.code = '{code}'")
    for _name, city in data["sites"]:
        if f" {fold(city)} " in folded:
            links.names.append(city)
            links.hints.append(f"\"{city}\": sites.city = '{city}'")
    for title in data["titles"]:
        # "Développeur(se) Senior" is written "développeur senior" by users.
        plain = fold(re.sub(r"\([^)]*\)", "", title))
        if len(plain) > 4 and f" {plain} " in folded:
            links.hints.append(f"\"{plain}\": job_positions.title = {_quote(title)}")
    for title in data["trainings"]:
        if f" {fold(title)} " in folded:
            links.hints.append(f"\"{title}\": trainings.title = {_quote(title)}")
    return links
