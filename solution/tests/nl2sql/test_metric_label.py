"""The label of a single value follows the metric the query computed (invented sentences)."""

from nl2sql import phrasing
from nl2sql.execution import Outcome

TAKEN = "SELECT SUM(taken_days) AS n FROM leave_balances WHERE leave_type_code = 'CP'"
LEFT = "SELECT accrued_days + carried_over_days - taken_days AS n FROM leave_balances WHERE year = 2026"


def answer(sql, sentence, lang="fr", value=7.5):
    return phrasing.build(Outcome(["n"], [[value]]), sentence, "Combien de jours ?", lang, None, sql)


def test_metric_of_the_query():
    assert phrasing.metric(TAKEN) == "taken"
    assert phrasing.metric(LEFT) == "remaining"
    assert phrasing.metric("SELECT COUNT(*) FROM employees") is None
    assert phrasing.metric(None) is None


def test_days_taken_are_never_called_a_balance():
    assert answer(TAKEN, "Votre solde de CP est de {value} jours.") == "Jours pris : 7,5."
    assert answer(TAKEN, "Your remaining paid leave is {value} days.", "en") == "Days taken: 7.5."


def test_a_balance_is_never_called_days_taken():
    assert answer(LEFT, "Vous avez pris {value} jours de RTT.") == "Solde restant : 7,5 jours."
    assert answer(LEFT, "You have used {value} days.", "en") == "Remaining balance: 7.5 days."


def test_a_matching_sentence_is_kept():
    assert answer(TAKEN, "Vous avez pris {value} jours de CP.") == "Vous avez pris 7,5 jours de CP."
    assert answer(LEFT, "Il vous reste {value} jours de CP.") == "Il vous reste 7,5 jours de CP."
    assert answer(LEFT, "Your balance after the days taken is {value} days.", "en").startswith("Your balance after")


def test_other_queries_are_unchanged():
    sql = "SELECT COUNT(*) AS n FROM employees"
    assert answer(sql, "Il reste {value} postes ouverts.", value=4) == "Il reste 4 postes ouverts."
    assert phrasing.build(Outcome(["n"], [[3]]), "Voici {value}.", "q", "fr") == "Voici 3."


def test_a_query_with_the_wrong_metric_goes_back_to_correction():
    from nl2sql import checks

    assert "taken_days only" in checks.wrong_metric(LEFT, "Combien de jours de RTT ai-je posés cette année ?")
    assert "taken_days only" in checks.wrong_metric(LEFT, "How many vacation days did I take last year?")
    assert "remaining balance" in checks.wrong_metric(TAKEN, "Quel est mon solde de CP ?")
    assert checks.wrong_metric(TAKEN, "How many days did I take?") is None
    assert checks.wrong_metric(LEFT, "Combien me reste-t-il de jours ?") is None
    assert checks.wrong_metric(LEFT, "Combien ai-je pris et combien me reste-t-il ?") is None  # both asked
    assert checks.wrong_metric("SELECT COUNT(*) FROM trainings", "How many trainings did I take?") is None


def test_a_model_sentence_starts_with_a_capital():
    assert answer(TAKEN, "vous avez pris {value} jours.") == "Vous avez pris 7,5 jours."


def test_the_unit_after_a_figure_takes_the_plural():
    assert phrasing.plural("Il vous reste 8 jour de RTT.") == "Il vous reste 8 jours de RTT."
    assert phrasing.plural("You have 3 day left.") == "You have 3 days left."
    assert phrasing.plural("Il reste 1 jour.") == "Il reste 1 jour."
    assert phrasing.plural("Il reste 1,5 jour.") == "Il reste 1,5 jour."
    assert phrasing.plural("Préavis de 2 mois.") == "Préavis de 2 mois."
    assert phrasing.plural("Vous avez 12 jours.") == "Vous avez 12 jours."
    assert answer(LEFT, "Votre solde de RTT est de {value} jour.", value=8) == "Votre solde de RTT est de 8 jours."
