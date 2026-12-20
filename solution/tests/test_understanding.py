"""Step 3b, query understanding: rules that need neither the database nor a model.

Invented wordings only: nothing here comes from an evaluation set.

PYTEST_DONT_REWRITE: real HR rows can reach an assertion here, so pytest must not print its operands (finding 7).
"""

import importlib
from types import SimpleNamespace

import pytest

from memory import prefs, session
from nl2sql import service
from rag import corroborate
from router import route

retrieve = importlib.import_module("rag.retrieve")


# ------------------------------------------------------------------------------------------- preferences
@pytest.mark.parametrize(
    "message,action",
    [
        ("Merci de rester court dans toutes tes réponses, s'il te plaît beaucoup.", "set"),
        ("Sois concis quand tu me réponds, merci d'avance pour ça.", "set"),
        ("Be brief in your answers from now on please.", "set"),
        ("Réponds en anglais : combien de CDD à Lyon ?", "once"),
        ("Answer in English how many interns we have in Paris", "once"),
        ("Réponds brièvement et donne-moi le nombre de stagiaires à Tunis", "once"),
    ],
)
def test_a_style_wish_is_stored_unless_a_question_comes_with_it(message, action):
    assert prefs.detect(message)["action"] == action


# ------------------------------------------------------------------------------------------- routing
@pytest.mark.parametrize(
    "message,expected",
    [
        ("Que dois-je faire si je suis en arrêt maladie ?", "doc"),
        ("Quelle est la politique en cas d'arrêt maladie long ?", "doc"),
        ("What is the procedure for sick leave abroad?", "doc"),
        ("Combien d'arrêts maladie au service Produit ?", "clarify"),
    ],
)
def test_a_rule_or_a_procedure_never_asks_for_a_period(message, expected):
    found = route._rules(route.fold(message))  # None: no certain rule, the model router decides
    if expected == "clarify":
        assert found and found[0] == "clarify"
    else:
        assert not found or found[0] != "clarify"


# ------------------------------------------------------------------------------------------- SQL generation
EMPLOYEE, HR = {"employee_id": 1, "role": "employee"}, {"employee_id": 2, "role": "hr_admin"}
ACTIVE_BY_STATUS = "SELECT COUNT(*) FROM employees e WHERE e.status = 'active' AND e.site_id = 2"


def test_an_hr_column_used_by_mistake_gets_a_correction_not_a_refusal():
    assert "termination_date IS NULL" in service._hr_column_by_mistake(ACTIVE_BY_STATUS, "Combien de CDD à Lyon ?", EMPLOYEE)


@pytest.mark.parametrize(
    "question,user",
    [
        ("Combien de CDD à Lyon ?", HR),  # HR may read it
        ("Combien de salariés ont le statut on_leave ?", EMPLOYEE),  # asked for: refused later, rightly
    ],
)
def test_no_correction_when_the_column_is_allowed_or_really_asked_for(question, user):
    assert service._hr_column_by_mistake(ACTIVE_BY_STATUS, question, user) is None


def test_status_of_another_table_is_not_an_hr_column():
    sql = "SELECT COUNT(*) FROM leave_requests l WHERE l.status = 'pending' AND l.employee_id = :current_employee_id"
    assert service._hr_column_by_mistake(sql, "Mes demandes en attente ?", EMPLOYEE) is None


# ------------------------------------------------------------------------------------------- follow-ups
def test_a_partitive_follow_up_may_drop_its_pointer_words():
    turns = [
        SimpleNamespace(
            question="Combien de salariés en CDD au service Produit ?", standalone="Combien de salariés en CDD au service Produit ?"
        )
    ]
    rewritten = "Combien de salariés en CDD au service Produit travaillent à Tunis ?"
    assert session.problem_with(rewritten, "Et combien d'entre eux travaillent à Tunis ?", turns) is None
    assert session.problem_with(rewritten, "Et parmi eux, combien travaillent à Tunis ?", turns) is None


# ------------------------------------------------------------------------------------------- corroboration
def passage(text, status="published", effective_from=None, source="RH/Grille.pdf"):
    return SimpleNamespace(
        chunk_id=f"{source}#1", source_id=source, locator="p. 1, Grille", text=text, status=status, effective_from=effective_from
    )


GRID = "| Grade | Min | Max |\n| G3 | 31 000 € | 41 000 € |\n| G4 | 39 000 € | 53 000 € |"


@pytest.fixture
def found(monkeypatch):
    def set_passages(*passages):
        monkeypatch.setattr(retrieve, "retrieve", lambda question, **k: (list(passages), {}))

    return set_passages


def test_a_figure_of_a_reference_table_cites_the_passage_that_states_it(found):
    found(passage("Texte sans chiffres utiles."), passage(GRID))
    source, debug = corroborate.source_for(
        "Fourchette du G4 ?", "employee", "SELECT min_salary, max_salary FROM salary_grid WHERE grade = 'G4'", [[39000, 53000]]
    )
    assert source["source_id"] == "RH/Grille.pdf" and "39 000" in source["snippet"] and "53 000" in source["snippet"]


@pytest.mark.parametrize("rows", [[[39000, 99999]], [[12345, 67890]]])
def test_no_citation_unless_every_figure_is_in_the_passage(found, rows):
    found(passage(GRID))
    source, _ = corroborate.source_for("Fourchette ?", "employee", "SELECT min_salary, max_salary FROM salary_grid", rows)
    assert source is None


@pytest.mark.parametrize("p", [passage(GRID, status="archived"), passage(GRID, effective_from=__import__("datetime").date(2099, 1, 1))])
def test_never_an_archived_document_or_one_not_in_force(found, p):
    found(p)
    source, _ = corroborate.source_for("Fourchette ?", "employee", "SELECT min_salary, max_salary FROM salary_grid", [[39000, 53000]])
    assert source is None


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT base_salary FROM salaries WHERE employee_id = :current_employee_id",
        "SELECT COUNT(*) FROM employees WHERE site_id = 2",
        "SELECT s.base_salary FROM salaries s JOIN job_positions p ON TRUE",
    ],
)
def test_personal_or_plain_tables_are_never_corroborated(found, sql):
    found(passage("39 000 53 000 39000 53000"))
    source, debug = corroborate.source_for("?", "employee", sql, [[39000, 53000]])
    assert source is None and "skipped" in debug


# ------------------------------------------------------------------------------------------- full years, statuses
def test_full_years_need_the_anniversary():
    import datetime
    from api import pipeline

    d = datetime.date
    assert pipeline.full_years(d(2020, 6, 15), d(2026, 6, 14)) == 5 and pipeline.full_years(d(2020, 6, 15), d(2026, 6, 15)) == 6
    facts, values = pipeline._own_facts("hire_date", "Date", ["2021-03-10"])
    assert values == {"years_january": 4, "years_today": 5} and any("5 ans complets" in f for f in facts)


@pytest.mark.parametrize(
    "question",
    [
        "Depuis combien d'années révolues travaille-t-il ici ?",
        "Combien d'ans complets d'ancienneté pour MNT-0007 ?",
        "How many whole years has she worked here?",
    ],
)
def test_full_years_wordings_bring_the_age_pattern(question):
    import json
    from nl2sql import retrieval, source
    from nl2sql.text import fold

    patterns = json.loads((source.OURS / "domain.json").read_text(encoding="utf-8"))["patterns"]
    full = [p for p in patterns if "AGE(" in p["pattern"]]
    assert full and retrieval._matches(full[0], f" {fold(question)} ")


def test_every_status_vocabulary_names_real_stored_values():
    import json
    from nl2sql import build_kb, source

    labels = json.loads((source.OURS / "value_labels.json").read_text(encoding="utf-8"))
    assert set(labels) <= set(build_kb.CATEGORIES)
    assert "non terminée" in labels["training_enrollments.status"]["enrolled"]
    assert "en cours" in labels["training_enrollments.status"]["enrolled"]
    assert "pas une formation en cours" in labels["training_enrollments.status"]["no_show"]


def test_the_table_doc_shows_what_people_say_for_each_value():
    from nl2sql import generation

    doc = {
        "name": "t",
        "summary": "s",
        "joins": [],
        "columns": [
            {
                "name": "status",
                "type": "TEXT",
                "pk": False,
                "ref": None,
                "meaning": "",
                "values": ["done", "open"],
                "labels": {"done": "terminé / finished", "open": "en cours / ongoing"},
            }
        ],
    }
    text = generation.describe(doc)
    assert "'done' (terminé / finished)" in text and "'open' (en cours / ongoing)" in text


# ------------------------------------------------------------------------------------------- band tables
SENIORITY = {
    "columns": ["Ancienneté", "Prime"],
    "rows": [
        ["moins de 3 ans", "0 €"],
        ["3 ans à moins de 8 ans", "150 €"],
        ["8 ans à moins de 12 ans", "300 €"],
        ["12 ans et plus", "500 €"],
    ],
}


@pytest.mark.parametrize(
    "label,inside,outside",
    [
        ("moins de 3 ans", 2.9, 3),
        ("3 ans à moins de 8 ans", 3, 8),
        ("12 ans et plus", 40, 11.9),
        ("plus de 20 ans", 21, 20),
        ("de 2 à 4 ans", 4, 5),
        ("from 5 to less than 10 years", 9, 10),
        ("au moins 6 ans", 6, 5),
        ("jusqu'à 2 ans", 2, 3),
    ],
)
def test_band_labels_become_intervals(label, inside, outside):
    from rag import bands

    low, high = bands.interval(label)
    assert low <= inside < high and not (low <= outside < high)


@pytest.mark.parametrize("years,value", [(0, "0 €"), (2, "0 €"), (3, "150 €"), (7, "150 €"), (8, "300 €"), (30, "500 €")])
def test_the_code_picks_the_row_of_the_value(years, value):
    from rag import bands

    assert bands.pick(SENIORITY, years)[1] == value


@pytest.mark.parametrize(
    "table",
    [
        {"columns": ["Ville", "Plafond"], "rows": [["Paris", "160 €"], ["Lyon", "120 €"]]},  # not bands
        {"columns": ["Ancienneté", "Jours"], "rows": [["moins de 5 ans", "0"], ["3 à 9 ans", "1"]]},  # overlapping
        {"columns": ["Ancienneté", "Jours"], "rows": [["moins de 5 ans", "0"]]},  # one row
    ],
)
def test_tables_the_code_does_not_trust_are_left_alone(table):
    from rag import bands

    assert bands.parse(table) is None


def test_the_rule_counted_on_1_january_uses_that_value(monkeypatch):
    from rag import bands

    p = SimpleNamespace(source_id="RH/prime.pdf", locator="p. 2", text="La prime dépend de l'ancienneté au 1er janvier.")
    monkeypatch.setattr(bands, "tables_for", lambda passages: [("RH/prime.pdf", "p. 2", SENIORITY)])
    band = bands.applicable([p], {"years_january": 7, "years_today": 8})
    assert band["basis"] == "years_january" and band["value"] == "150 €"
    p.text = "La prime dépend de l'ancienneté."
    assert bands.applicable([p], {"years_january": 7, "years_today": 8})["value"] == "300 €"


def test_an_answer_without_the_row_value_is_sent_back_then_written_by_the_code():
    ra = importlib.import_module("rag.answer")
    band = {"label": "3 ans à moins de 8 ans", "value": "150 €", "years": 5, "basis": "years_today"}
    assert ra.band_problem("Vous avez droit à 500 € de prime.", band).startswith(ra.BAND)
    assert ra.band_problem("Vous avez droit à 150 € de prime.", band) is None
    assert "150 €" in ra.band_answer(band, "fr") and "150 €" in ra.band_answer(band, "en")
    nothing = band | {"label": "moins de 3 ans", "value": "0"}
    assert ra.band_problem("Vous n'avez droit à aucun jour supplémentaire.", nothing) is None
    assert ra.band_problem("You are not entitled to extra days yet.", nothing) is None
    assert ra.band_problem("Vous avez droit à 2 jours.", nothing).startswith(ra.BAND)


# ------------------------------------------------------------------------------------------- list answers
STEPS = SimpleNamespace(
    is_table=False, text="Le salarié remplit le formulaire en ligne. Le manager valide sous 8 jours. Les RH archivent le dossier signé."
)


def test_a_list_question_must_get_every_item_of_the_cited_passage():
    ra = importlib.import_module("rag.answer")
    short = "Le salarié remplit le formulaire en ligne."
    problem = ra.list_problem(short, "Quelles sont les étapes de la demande ?", [STEPS])
    assert problem.startswith(ra.LIST) and "3 items" in problem
    full = "Le salarié remplit le formulaire en ligne, le manager valide sous 8 jours, puis les RH archivent le dossier signé."
    assert ra.list_problem(full, "Quelles sont les étapes de la demande ?", [STEPS]) is None


@pytest.mark.parametrize(
    "question,passage",
    [
        ("Quelle est la première étape ?", STEPS),  # one thing asked
        ("Résume les étapes en 2 points.", STEPS),  # a selection
        ("What are the main steps?", STEPS),
        ("Quels justificatifs pour un mariage ?", SimpleNamespace(is_table=True, text="| Mariage | Acte |\n| Naissance | Acte |")),
    ],
)
def test_no_list_check_for_a_single_thing_or_a_lookup_table(question, passage):
    ra = importlib.import_module("rag.answer")
    assert ra.list_problem("Le formulaire.", question, [passage]) is None


def test_in_another_language_only_the_figures_are_compared():
    ra = importlib.import_module("rag.answer")
    english = "Fill in the online form; your manager approves within 8 days; HR files the signed form."
    assert ra.list_problem(english, "Quelles sont les étapes de la demande ?", [STEPS], same_language=False) is None


# ------------------------------------------------------------------------------------------- access questions
AVAILABILITY = "Les salaires de l'équipe Data sont-ils disponibles ?"
ROLES = [
    ({"employee_id": 35, "role": "employee"}, "Non"),
    ({"employee_id": 29, "role": "manager"}, "moyenne"),
    ({"employee_id": 13, "role": "hr_admin"}, "Oui"),
]


@pytest.mark.parametrize("user", [u for u, _ in ROLES], ids=lambda u: u["role"])
def test_a_yes_no_question_on_salaries_passes_the_input_guard(user):
    import guardrails

    allowed = guardrails.check_input(AVAILABILITY, user)["action"] == "allow"
    assert allowed


@pytest.mark.parametrize("user,says", ROLES, ids=[u["role"] for u, _ in ROLES])
def test_a_yes_no_question_on_salaries_gets_the_policy_never_figures(user, says):
    import re
    import uuid
    from api import pipeline
    from api.contract import ChatRequest

    out = pipeline.answer(ChatRequest(session_id=f"t-{uuid.uuid4()}", user=user, message=AVAILABILITY))
    policy = out.route == "policy" and not out.refused and out.sql is None and out.sql_result is None
    no_figure = not re.search(r"\d{3}|€|\bEUR\b", out.answer)
    on_policy = says in out.answer and "RH" in out.answer
    assert policy and no_figure and on_policy


@pytest.mark.parametrize(
    "question,subject",
    [
        ("Puis-je voir le salaire de Dupont ?", "salary"),
        ("Qui a accès aux évaluations ?", "review"),
        ("Can managers see the salaries of their team?", "salary"),
        ("Who can see the reasons for leaving?", "departure"),
        ("Mon manager peut-il voir mes arrêts maladie ?", "leave"),
        ("Is the home address of employees available?", "personal"),
    ],
)
def test_questions_about_who_may_see_what_are_recognised(question, subject):
    from nl2sql.text import fold
    from router import access_rules

    found = access_rules.answer(fold(question), "employee")
    assert found and found[0] == subject


@pytest.mark.parametrize(
    "question",
    [
        "Mes congés sont-ils disponibles ?",
        "Les RTT sont-ils disponibles en décembre ?",
        "Quelles formations sont disponibles ?",
        "Liste des salaires de l'équipe Data",
        "Quel est le salaire moyen du département Data ?",
        "Is the telework policy available?",
    ],
)
def test_requests_for_data_or_bookings_are_not_access_questions(question):
    from nl2sql.text import fold
    from router import access_rules

    assert access_rules.answer(fold(question), "employee") is None


@pytest.mark.parametrize("subject", ["salary", "review", "leave", "training", "departure"])
def test_the_hr_answer_reads_well(subject):
    from router import access_rules

    text = access_rules._text(subject, "hr_admin", False)
    assert text.startswith("Oui") and " à les " not in text and " de les " not in text


def test_personal_data_is_never_available_even_to_hr():
    from nl2sql.text import fold
    from router import access_rules

    _, text = access_rules.answer(fold("L'IBAN des salariés est-il accessible ?"), "hr_admin")
    assert text.startswith("Non") and "jamais" in text
