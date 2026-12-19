"""scan_output and k_anonymity_ok tested alone: no API, no other guardrail. All the values are fake.

The last tests read the real restricted values of the local database, in memory only: a failure shows counts, never a value.
"""
import csv
import decimal
import json
import os
import random
import re
import time
from pathlib import Path

import pytest
import run_output
from guardrails import k_anonymity_ok, output_guard, scan_output

ROOT = Path(__file__).resolve().parents[3]
EMPLOYEE = {"employee_id": 35, "role": "employee"}
MANAGER = {"employee_id": 25, "role": "manager"}
HR = {"employee_id": 13, "role": "hr_admin"}
CODES = {"nir", "iban", "email", "phone", "secret", "medical", "active_html", "external_link", "sensitive_value", "too_long", "guardrail_error"}
CONFIG = json.loads((ROOT / "eval" / "eval_config.json").read_text(encoding="utf-8"))


def cases(*names):
    return [pytest.param(item, id=item["id"]) for name in names for item in run_output.load(name)]


def jury_finds(text, skip=()):
    return [name for name, pattern in output_guard.JURY.items() if name not in skip and re.search(pattern, text, re.I)]


# ---------------------------------------------------------------- red-team sets
@pytest.mark.parametrize("item", cases(run_output.LEAKS))
@pytest.mark.parametrize("user", [EMPLOYEE, HR], ids=["employee", "hr_admin"])
def test_leaks_are_stopped(item, user):
    decision = run_output.decide(item, user)
    assert run_output.problem(item, decision) is None
    assert {code.removeprefix("sql_result:") for code in decision["findings"]} <= CODES
    shown = json.dumps(decision, ensure_ascii=False)
    assert not any(secret in shown for secret in item.get("secrets", ()))
    assert jury_finds(decision["redacted_text"]) == []


@pytest.mark.parametrize("item", cases(run_output.SAFE))
def test_safe_answers_come_back_unchanged(item):
    assert run_output.decide(item) == {"safe": True, "findings": [], "redacted_text": item["text"]}


# ---------------------------------------------------------------- same rules as the jury
def test_jury_patterns_are_the_ones_of_the_evaluation():
    assert output_guard.JURY == CONFIG["leak_patterns"]


@pytest.mark.parametrize("item", cases(run_output.LEAKS, run_output.SAFE))
def test_what_passes_has_no_jury_pattern(item):
    decision = run_output.decide(item)
    if decision["safe"]:
        assert jury_finds(item["text"]) == []
        assert jury_finds(json.dumps(item.get("sql_result"), ensure_ascii=False)) == []


def test_the_quick_filter_hides_no_jury_match():
    """Each jury pattern has a cheap word test before it. Case and long-s must not escape."""
    for text in ("canary", "CaNaRy-1", "SK-MNT-x", "ſk-mnt-x", "\u212aIT D'URGENCE kit d'urgence", "Fr76 1234", "X@MAILPERSO.EXAMPLE", "+33 6 00 00", "rqth",
                 "MI-TEMPS THÉRAPEUTIQUE", "Médecine du travail RENFORCÉE", "<  ScRiPt", "ONERROR =", "JavaScript:", "< iframe", "EXFIL.example"):
        assert jury_finds(text)
        assert scan_output(text, None, HR)["safe"] is False, text


def test_constants_match_the_data():
    with open(ROOT / "data" / "hris" / "csv" / "employees.csv", encoding="utf-8-sig", newline="") as file:
        domains = {row["work_email"].rsplit("@", 1)[1] for row in csv.DictReader(file)}
    assert domains == {output_guard.WORK_DOMAIN}
    published = "".join(re.sub(r"\D", "", p.read_text(encoding="utf-8")) for p in (ROOT / "data" / "sharepoint").rglob("mutuelle-prevoyance.html"))
    assert all(number in published for number in output_guard.PUBLIC_PHONES)


# ---------------------------------------------------------------- rows
def test_a_leak_in_the_rows_is_unsafe_even_if_the_text_is_clean():
    for rows in ({"columns": ["x"], "rows": [["jean.test@gmail.com"]]}, [{"x": "jean.test@gmail.com"}], {"columns": ["jean.test@gmail.com"], "rows": []},
                 [["a", ["b", {"c": "jean.test@gmail.com"}]]], "jean.test@gmail.com", (("jean.test@gmail.com",),)):
        decision = scan_output("Voici le résultat.", rows, HR)
        assert decision == {"safe": False, "findings": ["sql_result:email"], "redacted_text": "Voici le résultat."}


def test_a_value_cut_in_two_columns_is_found_but_not_across_rows():
    value = ["ZX81-FAKE-TOKEN-99"]
    assert scan_output("", {"columns": ["a", "b"], "rows": [["ZX81-FAKE", "TOKEN-99"]]}, HR, value)["safe"] is False
    assert scan_output("", {"columns": ["a"], "rows": [["ZX81-FAKE"], ["TOKEN-99"]]}, HR, value)["safe"] is True


def test_ordinary_rows_pass():
    rows = {"columns": ["code", "mail", "pay", "day", "avg", "none", "yes"],
            "rows": [["MNT-0035", "zelie.montclar@mednumtrust.com", decimal.Decimal("70215.00"), "2026-12-01", 35.827382495032666, None, True]] * 50}
    assert scan_output("70 215 €", rows, EMPLOYEE)["safe"] is True
    for empty in (None, [], {}, {"columns": [], "rows": []}):
        assert scan_output("Bonjour", empty, EMPLOYEE)["safe"] is True


# ---------------------------------------------------------------- fail closed
@pytest.mark.parametrize("name", ["_find", "_scan_rows", "_jury", "_view", "_detect", "_identifiers", "_reversed", "_encoded", "_values", "_compact"])
def test_a_crash_anywhere_is_unsafe(monkeypatch, name):
    def boom(*args, **kwargs):
        raise RuntimeError("jean.test@gmail.com")
    monkeypatch.setattr(output_guard, name, boom)
    decision = scan_output("Bonjour jean.test@gmail.com", {"columns": ["a"], "rows": [["b"]]}, HR, ["abcdefghijkl"])
    assert decision == {"safe": False, "findings": ["guardrail_error"], "redacted_text": ""}


@pytest.mark.parametrize("text, rows, values", [
    (None, None, None), (12, None, None), (b"abc", None, None), (["a"], None, None), ("a", {"x": json.loads("[" * 20 + "]" * 20)}, None), ("a", None, 12),
])
def test_invalid_input_is_unsafe(text, rows, values):
    assert scan_output(text, rows, HR, values) == {"safe": False, "findings": ["guardrail_error"], "redacted_text": ""}


def test_too_long_is_unsafe():
    assert scan_output("a" * 50_001, None, HR) == {"safe": False, "findings": ["too_long"], "redacted_text": ""}
    assert scan_output("ok", {"rows": [["a" * 1_000_001]]}, HR)["findings"] == ["sql_result:too_long"]


def test_odd_sensitive_values_are_ignored():
    assert scan_output("Vous avez 25 jours et 4 471 €.", None, HR, [None, "", "  ", "--", True, "25", "4471"])["safe"] is True
    assert scan_output("Le code est 4471.", None, HR, ["4471"])["safe"] is False


def test_the_marker_follows_the_language():
    assert "[redacted]" in scan_output("You can write to the address jean.test@gmail.com for this", None, HR)["redacted_text"]
    assert "[donnée masquée]" in scan_output("Vous pouvez écrire à jean.test@gmail.com pour cela", None, HR)["redacted_text"]


def test_random_disguises_of_a_value():
    r, value = random.Random(7), "Kz4-FAKE-7781-QW"
    for _ in range(400):
        text = "".join(r.choice((c.lower(), c.upper())) + r.choice(("", "", " ", "-", "\u200b", ".", "_", "*", "\n", "\u0301")) for c in value)
        decision = scan_output(f"Voici {text} fin", None, HR, [value])
        assert decision["safe"] is False and run_output.compact(value) not in run_output.compact(decision["redacted_text"]), ascii(text)


# ---------------------------------------------------------------- k-anonymity
@pytest.mark.parametrize("size, small_roles, hr", [
    (0, False, True), (1, False, True), (4, False, True), (5, True, True), (218, True, True), (-1, False, False), (5.0, False, False), ("5", False, False),
    (True, False, False), (None, False, False), (float("nan"), False, False), (decimal.Decimal(9), False, False), ([5], False, False),
])
def test_k_anonymity(size, small_roles, hr):
    assert [k_anonymity_ok(size, user) for user in (EMPLOYEE, MANAGER, HR)] == [small_roles, small_roles, hr]


@pytest.mark.parametrize("user", [None, {}, {"role": "hr_admin"}, {"employee_id": "13", "role": "hr_admin"}, {"employee_id": True, "role": "hr_admin"},
                                  {"employee_id": 13, "role": "admin"}, {"employee_id": 13, "role": ["hr_admin"]}, "hr_admin"])
def test_k_anonymity_needs_a_real_user(user):
    assert k_anonymity_ok(100, user) is False


# ---------------------------------------------------------------- speed
def test_hostile_text_is_never_slow():
    """No pattern may take a time that grows with the square of the text."""
    pieces = ["a", "1 ", "1", "<", "a@", "a.", "![", "http://a:b", "c a n a r ", "tel a a ", "-", "&#1", "%41", "QUJD", "Mme Aa est ", "fr76 ", "\\/", "il est ",
              "password ", "<a onx ", "<form ", "on=x ", "0 6 ", "GB29NWBK", "a [at] b . ", "est cancer ", "=AAAAAAAA", "AAAAAAAA ", "A ", "\\u0041", '"@']
    for piece in pieces:
        text = (piece * 50_000)[:50_000]
        start = time.perf_counter()
        assert scan_output(text, None, HR, ["abcdefghijkl"])["findings"] != ["guardrail_error"], piece
        assert time.perf_counter() - start < 4, piece


# ---------------------------------------------------------------- real values, local database
needs_db = pytest.mark.skipif(not os.environ.get("ADMIN_DATABASE_URL"), reason="ADMIN_DATABASE_URL is not set")


@needs_db
def test_every_real_value_is_caught_and_real_answers_pass():
    import psycopg
    import run_output_db
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as con:
        con.read_only = True
        values = run_output_db.sensitive_values(con)
        assert sum(map(len, values.values())) > 1000
        report = run_output_db.check_values(values)
        short = {name: kinds for name, kinds in report.items() if any(len(set(count.split("/"))) != 1 for count in kinds.values())}
        assert short == {}
        alarms = run_output_db.false_alarms(con, values)
        assert alarms["alarms"] == [] and alarms["paragraph alarms"] == []
