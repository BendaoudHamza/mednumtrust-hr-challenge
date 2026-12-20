"""Run ONCE by a developer, never at startup:  python -m nl2sql.offline entities|examples

Writes data/entities.json and data/examples.jsonl, which are versioned and reviewed by hand.
The model proposes, code checks: a paraphrase that changes a year, a code or a name is rejected.
"""

import json
import re
import sys
from collections import Counter

import sqlglot
from sqlglot import exp

from core import ollama
from nl2sql import source
from nl2sql.text import fold, main_clause, normalize

SAMPLES = 5  # multi-sample voting (README:100)
STRONG = 4  # an entity is "strong" when at least 4 samples out of 5 name it

ENTITIES = {
    "type": "object",
    "required": ["purpose", "entities"],
    "properties": {"purpose": {"type": "string"}, "entities": {"type": "array", "items": {"type": "string"}, "maxItems": 10}},
}
PARTS = {
    "type": "object",
    "required": ["entities", "main_clause", "details"],
    "properties": {
        "entities": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
        "main_clause": {"type": "string"},
        "details": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
    },
}
PARAPHRASES = {
    "type": "object",
    "required": ["french_1", "french_2", "english"],
    "properties": {k: {"type": "string"} for k in ("french_1", "french_2", "english")},
}

# The seed pairs carry no role. Who may be answered with each of them, from the matrix of business_rules.md.
EVERYONE, MANAGERS, HR = ["employee", "manager", "hr_admin"], ["manager", "hr_admin"], ["hr_admin"]
ROLES = {
    1: EVERYONE,
    2: EVERYONE,
    3: EVERYONE,
    4: HR,
    5: EVERYONE,
    6: HR,
    7: HR,
    8: HR,
    9: EVERYONE,
    10: HR,
    11: HR,
    12: EVERYONE,
    13: HR,
    14: EVERYONE,
    15: HR,
    16: EVERYONE,
    17: EVERYONE,
    18: HR,
}
# Seeds 5, 8 and 18 name a person. We add the version scoped to whoever is asking, with a bound parameter.
SCOPED = [
    (
        "05-self",
        "Liste des salariés de mon équipe",
        MANAGERS,
        "SELECT e.first_name, e.last_name FROM employees e WHERE e.manager_id = :current_employee_id AND e.termination_date IS NULL",
    ),
    (
        "08-self",
        "Mon solde de RTT restant en 2026",
        EVERYONE,
        "SELECT b.accrued_days + b.carried_over_days - b.taken_days AS remaining FROM leave_balances b "
        "WHERE b.employee_id = :current_employee_id AND b.year = 2026 AND b.leave_type_code = 'RTT'",
    ),
    (
        "18-self",
        "Mon historique de salaire",
        EVERYONE,
        "SELECT s.effective_date, s.base_salary, s.change_reason FROM salaries s "
        "WHERE s.employee_id = :current_employee_id ORDER BY s.effective_date",
    ),
]


def build_entities():
    out = {}
    system = (
        "You document an HR database for a text-to-SQL system. Given one table, return its purpose in one sentence "
        "and up to 10 business entities it answers questions about: short singular noun phrases in English, "
        "lower case, no column names."
    )
    for name, doc in source.table_documents().items():
        columns = "\n".join(f"- {c['name']}: {c['meaning']}" for c in doc["columns"])
        votes, purposes = Counter(), []
        for seed in range(SAMPLES):
            text, _ = ollama.chat(
                system, f"Table {name}\n{doc['summary']}\n{columns}", schema=ENTITIES, temperature=0.7, seed=seed, max_tokens=300
            )
            sample = json.loads(text)
            purposes.append(sample["purpose"])
            votes.update({re.sub(r"(?<![su])s$", "", fold(e)) for e in sample["entities"] if fold(e)})
        out[name] = {
            "purpose": purposes[0],
            "samples": SAMPLES,
            "entities": [e for e, n in votes.most_common() if n >= 2],
            "strong_entities": [e for e, n in votes.most_common() if n >= STRONG],
            "stability": round(sum(votes.values()) / (SAMPLES * len(votes)), 2),
        }
        print(name, out[name]["stability"], out[name]["strong_entities"], flush=True)
    (source.OURS / "entities.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def sources_and_operations(sql):
    """V and O, read from the SQL itself rather than asked to a model."""
    tree = sqlglot.parse_one(sql, read="postgres")
    ctes = {c.alias for c in tree.find_all(exp.CTE)}
    tables = sorted({t.name for t in tree.find_all(exp.Table)} - ctes)
    columns = sorted({c.name for c in tree.find_all(exp.Column)})
    kinds = {
        "aggregate": exp.AggFunc,
        "group by": exp.Group,
        "order by": exp.Order,
        "join": exp.Join,
        "filter": exp.Where,
        "limit": exp.Limit,
        "subquery": exp.Subquery,
        "cte": exp.CTE,
        "arithmetic": exp.Binary,
    }
    binary = (exp.Add, exp.Sub, exp.Div)
    return (
        {"tables": tables, "columns": columns},
        [k for k, node in kinds.items() if (tree.find(*binary) if node is exp.Binary else tree.find(node))],
    )


def literals(text):
    """What a paraphrase must keep: years, numbers, employee codes."""
    return sorted(re.findall(r"\d+", text))


def build_examples():
    seeds = [
        json.loads(line)
        for line in (source.DATA_DIR / "nl2sql_seed" / "examples.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    todo = [(f"{i:02}", s["question"], ROLES[i], s["sql"].rstrip(";")) for i, s in enumerate(seeds, 1)] + SCOPED
    lines = []
    for eid, question, roles, sql in todo:
        text, _ = ollama.chat(
            "You analyse an HR question. entities: business nouns it is about, in English, singular, lower case. "
            "main_clause: the question in its own language WITHOUT any filter (no year, no place, no person). "
            "details: the filters only.",
            question,
            schema=PARTS,
            max_tokens=250,
        )
        parts = json.loads(text)
        best = None
        for seed in range(12):
            text, _ = ollama.chat(
                "Reformule une question RH sans changer son sens : deux façons différentes en français naturel, "
                "puis une en anglais. Garde exactement les années, codes, noms de personnes et de lieux. "
                "N'ajoute aucune information et ne réponds pas à la question.",
                f"Question : {question}\nRequête SQL correspondante, pour le sens : {sql}",
                schema=PARAPHRASES,
                temperature=0.6,
                seed=seed,
                max_tokens=250,
            )
            p = json.loads(text)
            candidates = [p["french_1"], p["french_2"], p["english"]]
            distinct = len({fold(c) for c in candidates + [question]}) == 4
            sound = all(literals(c) == literals(question) and "SELECT" not in c and len(c) < 2.5 * len(question) + 20 for c in candidates)
            if distinct and sound:
                best = candidates
                break
        assert best, f"no valid paraphrases for {eid}"
        tables, operations = sources_and_operations(sql)
        lines.append(
            {
                "id": eid,
                "question": question,
                "sql": sql,
                "roles": roles,
                "normalized": normalize(question),
                "entities": parts["entities"],
                "main_clause": main_clause(question, ["Lyon", "Emma Ouali"]),
                "main_clause_llm": parts["main_clause"],
                "details": parts["details"],
                "sources": tables,
                "operations": operations,
                "paraphrases": best,
            }
        )
        print(eid, question, "->", best, flush=True)
    (source.OURS / "examples.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in lines), encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    {"entities": build_entities, "examples": build_examples}[sys.argv[1]]()
