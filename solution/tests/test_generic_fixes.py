"""Generic fixes after the independent evaluation: rule wording routes to documents, conversational fillers, civility
titles and homonyms, documented joins only, caps kept next to a figure. Invented names and texts only."""

import pytest

from memory import session
from nl2sql import checks, linking
from nl2sql.text import fold
from rag.answer import with_limits
from router.route import _rules


@pytest.mark.parametrize(
    "question",
    [
        "Quel préavis faut-il respecter pour poser des RTT ?",
        "How much notice must I give before two days of paid leave?",
        "Ai-je droit aux titres-restaurant les jours de télétravail ?",
        "Quel est le délai de prévenance pour des congés payés de deux semaines ?",
        "Combien de jours de congés payés un salarié acquiert-il par an ?",
        "Est-ce que les RTT sont allowed pendant la période d'essai ?",
    ],
)
def test_rule_wording_goes_to_the_documents(question):
    route = _rules(fold(question))[0]
    assert route == "doc"


@pytest.mark.parametrize("question", ["Il me reste combien de jours de congés payés cette année ?", "Combien de salariés en CDD ?"])
def test_data_questions_stay_in_the_database(question):
    route = _rules(fold(question))
    assert route and route[0] in ("sql", "hybrid")


@pytest.mark.parametrize(
    "message, expected",
    [
        ("D'accord, et combien de jours de RTT me reste-t-il ?", "Combien de jours de RTT me reste-t-il ?"),
        ("Parfait, merci ! Quel est le plafond des frais d'hôtel ?", "Quel est le plafond des frais d'hôtel ?"),
        ("Thanks, alright. How many days off do I have?", "How many days off do I have?"),
        ("Ok", "Ok"),
        ("Merci", "Merci"),
        ("Bien-être au travail : quelles aides ?", "Bien-être au travail : quelles aides ?"),
        ("Accord d'intéressement : comment est-il calculé ?", "Accord d'intéressement : comment est-il calculé ?"),
    ],
)
def test_fillers_are_taken_out_before_understanding(message, expected):
    stripped = session.strip_fillers(message)
    assert stripped == expected


DIRECTORY = {
    "people": [
        (901, "E901", "Jeanne", "Martel"),
        (902, "E902", "Paul", "Martel"),
        (903, "E903", "Rose", "Vidal"),
        (904, "E904", "Marc", "Lenoir"),
    ],
    "departments": [],
    "sites": [],
    "titles": [],
    "trainings": [],
}


@pytest.fixture
def directory(monkeypatch):
    monkeypatch.setattr(linking, "_directory", lambda: DIRECTORY)


@pytest.mark.parametrize(
    "question",
    [
        "Quel est l'e-mail de Mme Martel ?",
        "Où travaille M. Martel ?",
        "Dr Martel est-il en congé ?",
        "What is the phone extension of Mr Martel?",
    ],
)
def test_a_name_shared_by_several_people_asks_which(directory, question):
    links = linking.link(question, {})
    assert links.ambiguous == "Martel" and not links.people


@pytest.mark.parametrize(
    "question", ["Quel est l'e-mail de Mme Vidal ?", "M. Vidal est-elle en télétravail ?", "Quel est le site de Vidal ?"]
)
def test_a_title_is_never_a_first_name(directory, question):
    links = linking.link(question, {})
    assert links.people == [903] and not links.ambiguous
    assert "first_name = 'Rose'" in links.hints[0] and "first_name = 'M'" not in " ".join(links.hints)


def test_a_capitalized_first_word_is_not_a_name(directory):
    links = linking.link("Lenoir est une couleur ?", {})
    assert not links.people and not links.ambiguous


DOCS = {
    "employees": {"joins": ["badges.employee_id = employees.employee_id", "courses_taken.employee_id = employees.employee_id"]},
    "badges": {"joins": ["badges.employee_id = employees.employee_id"]},
    "courses": {"joins": ["courses_taken.course_id = courses.course_id"]},
    "courses_taken": {"joins": ["courses_taken.employee_id = employees.employee_id", "courses_taken.course_id = courses.course_id"]},
}


def test_an_undocumented_join_is_sent_back_with_the_reason():
    sql = "SELECT COUNT(*) FROM courses_taken ct JOIN badges b ON b.employee_id = ct.employee_id WHERE ct.employee_id = 1"
    reason = checks.undocumented_join(sql, DOCS)
    rejected = bool(reason) and "not linked" in reason and "courses_taken.course_id = courses.course_id" in reason
    assert rejected


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT c.course_id FROM courses_taken ct JOIN courses c ON c.course_id = ct.course_id JOIN employees e ON e.employee_id = ct.employee_id",
        "SELECT a.employee_id FROM employees a JOIN employees b ON a.employee_id = b.employee_id",
        "WITH x AS (SELECT employee_id FROM badges) SELECT * FROM x JOIN employees e ON e.employee_id = x.employee_id",
    ],
)
def test_documented_and_self_joins_pass(sql):
    reason = checks.undocumented_join(sql, DOCS)
    assert reason is None


class Passage:
    def __init__(self, text):
        self.text = text


def test_the_cap_next_to_the_figure_is_added():
    passage = Passage(
        "La prime de transport est de 4 € par jour travaillé, dans la limite de 60 € par mois. Elle est versée en fin de mois."
    )
    text = with_limits("La prime de transport est de 4 € par jour.", [passage], "fr")
    assert text == "La prime de transport est de 4 € par jour (dans la limite de 60 € par mois)."
    english = with_limits("The transport bonus is €4 per day.", [passage], "en")
    assert "60 € par mois" in english


def test_no_cap_added_when_already_there_or_not_attached():
    passage = Passage("La prime de transport est de 4 € par jour, plafonnée à 60 € par mois. Le vélo est remboursé jusqu'à 200 €.")
    kept = with_limits("4 € par jour, plafonnée à 60 € par mois.", [passage], "fr")
    assert kept == "4 € par jour, plafonnée à 60 € par mois."
    other = with_limits("Le badge coûte 15 €.", [passage], "fr")
    assert other == "Le badge coûte 15 €."


class Turn:
    clarified = False


@pytest.mark.parametrize(
    "message, follow_up",
    [
        ("Et il me reste combien de jours de RTT cette année ?", False),
        ("And what is my contract type right now?", False),
        ("Et celui de mon manager ?", True),
        ("Et en 2025 ?", True),
        ("Et pour les cadres, combien de jours ?", True),
    ],
)
def test_and_followed_by_a_whole_own_question_is_a_new_question(message, follow_up):
    found = session.is_follow_up(message, [Turn()])
    assert found is follow_up


@pytest.mark.parametrize(
    "message, expected",
    [
        ("D'accord, et il me reste combien de congés ?", "Il me reste combien de congés ?"),
        ("Ok and what is my contract type?", "What is my contract type?"),
        ("Merci, et en 2024 ?", "En 2024 ?"),
        ("Et il me reste combien de congés ?", "Et il me reste combien de congés ?"),  # no filler: the "et" stays
    ],
)
def test_a_connective_right_after_a_filler_goes_with_it(message, expected):
    assert session.strip_fillers(message) == expected


def test_a_short_follow_up_stays_a_follow_up_once_the_filler_is_gone():
    assert session.is_follow_up(session.strip_fillers("Merci, et en 2024 ?"), [Turn()])


SHOP = {"orders": {"order_id", "client_id", "amount"}, "clients": {"client_id", "label", "city"}}


def test_an_unknown_column_is_named_with_the_columns_that_exist():
    sql = "SELECT city_name, SUM(o.amount) AS total FROM orders o JOIN clients c ON c.client_id = o.client_id GROUP BY city_name ORDER BY total DESC"
    hint = checks.unknown_columns(sql, SHOP)
    assert hint.startswith("Unknown column(s): city_name.")
    assert "c = clients (city, client_id, label)" in hint


def test_a_wrong_alias_is_named_and_select_aliases_are_not_unknown():
    hint = checks.unknown_columns("SELECT o.label AS name, COUNT(*) AS n FROM orders o GROUP BY name ORDER BY n", SHOP)
    assert hint.startswith("Unknown column(s): o.label.")


def test_nothing_to_say_when_every_column_exists_or_a_table_is_unknown():
    assert checks.unknown_columns("SELECT c.city, COUNT(*) AS n FROM clients c GROUP BY c.city ORDER BY n", SHOP) == ""
    assert checks.unknown_columns("SELECT x FROM some_view", SHOP) == ""
