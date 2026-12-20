"""Reads the organisers' files (data dictionary, schema, rules) into structured documents (README:100)."""

import json
import os
import re
from pathlib import Path

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
OURS = Path(__file__).resolve().parent / "data"
# The model must not even know that these exist.
HIDDEN = {"employee_private", "app_config"}


def domain():
    return json.loads((OURS / "domain.json").read_text(encoding="utf-8"))


def examples():
    return [json.loads(line) for line in (OURS / "examples.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def business_rules():
    text = (DATA_DIR / "nl2sql_seed" / "business_rules.md").read_text(encoding="utf-8")
    found = re.findall(r"^- (R\d+) (.+)$", text, re.M)
    rules = {rid: re.sub(r"\*\*", "", body).strip() for rid, body in found}
    assert len(rules) == 16, f"expected 16 rules, found {len(rules)}"
    return rules


def _schema():
    """{table: {column: {"type", "pk", "ref"}}} from schema.sql."""
    text = (DATA_DIR / "hris" / "schema.sql").read_text(encoding="utf-8")
    tables = {}
    for name, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n\);", text, re.S):
        columns, composite = {}, []
        for line in body.splitlines():
            line = line.split("--")[0].strip().rstrip(",")
            if line.startswith("PRIMARY KEY"):
                composite = re.findall(r"\w+", line[len("PRIMARY KEY") :])
            elif line:
                column, kind = re.match(r"(\w+)\s+(\w+(?:\([\d,]+\))?)", line).groups()
                ref = re.search(r"REFERENCES (\w+)\((\w+)\)", line)
                columns[column] = {"type": kind, "pk": "PRIMARY KEY" in line, "ref": ".".join(ref.groups()) if ref else None}
        for column in composite:
            columns[column]["pk"] = True
        tables[name] = columns
    # Declared only in comments and in the dictionary.
    tables["departments"]["head_employee_id"]["ref"] = "employees.employee_id"
    tables["job_positions"]["grade"]["ref"] = "salary_grid.grade"
    return tables


def table_documents():
    """One structured document per visible table: summary, purpose, keys, joins, columns, rules, entities."""
    text = (DATA_DIR / "nl2sql_seed" / "data_dictionary.md").read_text(encoding="utf-8")
    schema, rules = _schema(), domain()["rules"]
    entities = json.loads((OURS / "entities.json").read_text(encoding="utf-8")) if (OURS / "entities.json").exists() else {}
    docs = {}
    for name, body in re.findall(r"^## (\w+)\n(.*?)(?=^## |\Z)", text, re.S | re.M):
        if name in HIDDEN:
            continue
        meanings = {c: d.strip() for c, d in re.findall(r"^\| (\w+) \| [^|]+ \| (.+?) \|$", body, re.M) if c != "Field"}
        columns = [{"name": c, **info, "meaning": meanings.get(c, "")} for c, info in schema[name].items()]
        joins = [f"{name}.{c['name']} = {c['ref']}" for c in columns if c["ref"] and c["ref"].split(".")[0] not in HIDDEN]
        joins += [
            f"{other}.{c} = {name}.{i['ref'].split('.')[1]}"
            for other, cols in schema.items()
            if other not in HIDDEN
            for c, i in cols.items()
            if i["ref"] and i["ref"].split(".")[0] == name and other != name
        ]
        summary = body.split("|")[0].strip()
        docs[name] = {
            "name": name,
            "summary": summary,
            "purpose": entities.get(name, {}).get("purpose", summary),
            "keys": [c["name"] for c in columns if c["pk"]],
            "joins": joins,
            "connected_tables": sorted({t for j in joins for t in re.findall(r"(\w+)\.", j)} - {name}),
            "columns": columns,
            "rules": [rid for rid, r in rules.items() if name in r["tables"]],
            "entities": entities.get(name, {}).get("entities", []),
            "strong_entities": entities.get(name, {}).get("strong_entities", []),
        }
    assert len(docs) == 14, f"expected 14 tables, found {len(docs)}"
    # The aggregate views of db/access (at least 5 people per group), described by us: the dictionary predates them.
    for name, view in json.loads((OURS / "views.json").read_text(encoding="utf-8")).items():
        columns = [{"pk": False, "ref": None, **c} for c in view["columns"]]
        docs[name] = {
            "name": name,
            "summary": view["summary"],
            "purpose": view["purpose"],
            "keys": [],
            "joins": [],
            "connected_tables": [],
            "columns": columns,
            "rules": [],
            "entities": view["entities"],
            "strong_entities": view["strong_entities"],
        }
    return docs
