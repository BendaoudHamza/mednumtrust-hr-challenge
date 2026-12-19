"""Links words of the question to exact database values, so that the model does not have to guess them."""
import re
import time
from dataclasses import dataclass, field

from core.database import reader
from nl2sql.text import fold

_cache = {"at": 0.0, "data": None}
TTL = 600       # seconds


@dataclass
class Links:
    hints: list[str] = field(default_factory=list)
    people: list[int] = field(default_factory=list)         # employees named in the question
    names: list[str] = field(default_factory=list)          # values to remove from the main clause


def _compact(text):
    return fold(text).replace(" ", "")


def _quote(value):
    return "'" + value.replace("'", "''") + "'"


def _nickname(code, nicknames, question, folded):
    """R16, whatever the article: "la data", "au support", "l'équipe data", "the sales team"."""
    for nick in (n for n, c in nicknames.items() if c == code):
        word = nick.split()[-1]
        if word == "it" and not re.search(r"\bIT\b", question):
            continue        # the English pronoun
        if re.search(rf" (la|le|les|l|au|aux|du|de|des|en|chez|in|equipe|departement|service) {word} "
                     rf"| {word} (team|department) ", folded):
            return word
    return None


def _directory():
    """Directory data only: open to every role (business_rules.md:26)."""
    if _cache["data"] is None or time.monotonic() - _cache["at"] > TTL:
        with reader(0, "employee") as con:      # directory columns only
            _cache["data"] = {
                "people": con.execute("SELECT employee_id, employee_code, first_name, last_name FROM employees").fetchall(),
                "departments": con.execute("SELECT code, name FROM departments").fetchall(),
                "sites": con.execute("SELECT name, city FROM sites").fetchall(),
                "titles": [r[0] for r in con.execute("SELECT DISTINCT title FROM job_positions")],
                "trainings": [r[0] for r in con.execute("SELECT title FROM trainings")]}
            _cache["at"] = time.monotonic()
    return _cache["data"]


def link(question, nicknames):
    data, links = _directory(), Links()
    folded = f" {fold(question)} "
    words = folded.split()
    # "Ben Ali", "Benali" and "ben-ali" are the same to a reader: compare without spaces.
    runs = {"".join(words[i:i + n]) for i in range(len(words)) for n in range(1, 6)}

    for employee_id, code, first, last in data["people"]:
        full = {_compact(first + last), _compact(last + first)}
        if full & runs or re.search(rf"\b{code}\b", question, re.I):
            links.people.append(employee_id)
            links.names += [f"{first} {last}"]
            links.hints.append(f"{first} {last} ({code}): first_name = {_quote(first)} AND last_name = {_quote(last)}")
    for code, name in data["departments"]:
        nick = _nickname(code, nicknames, question, folded)
        if nick or f" {fold(name)} " in folded:
            links.names.append(nick or name)
            links.hints.append(f"\"{nick or name}\": departments.code = '{code}'")
    for name, city in data["sites"]:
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
