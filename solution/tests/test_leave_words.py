"""Everyday words for paid leave: "vacances", "holidays", "days off", "time off", "PTO" mean congés payés (CP), not RTT
and not off-topic; "je voulais dire vacances" right after an answer corrects the previous question. Invented sentences."""

import pytest

from memory import session
from nl2sql import source
from nl2sql.retrieval import _matches, reformulate
from nl2sql.text import fold
from rag import glossary
from router import rules

FR = [
    "Il me reste combien de jours de vacances cette année ?",
    "Combien de jours de vacance ai-je posés en mars ?",
    "Quel est mon solde de congés payés ?",
    "Combien de jours off me restent ?",
]
EN = [
    "How many holidays have I got left?",
    "How many vacation days did my team take in May?",
    "How much time off do I have this year?",
    "What is my PTO balance?",
    "How many days off can I still take?",
]


@pytest.mark.parametrize("question", FR + EN)
def test_leave_words_are_data_questions_for_the_router(question):
    assert rules.is_data_question(fold(question))
    assert not rules.OFF_TOPIC.search(fold(question))


@pytest.mark.parametrize("question", FR + EN)
def test_leave_words_bring_the_paid_leave_rule_and_not_rtt(question):
    domain = source.domain()
    folded = f" {fold(question)} "  # as nl2sql.retrieval._find_rules pads it
    rule = domain["rules"]["R17"]
    assert _matches(rule, folded) and "leave_type_code = 'CP'" in rule["pattern"]
    added = reformulate(question, domain["glossary"])
    assert "paid leave" in added and "rtt" not in added.lower()


@pytest.mark.parametrize("words", ["vacances", "vacance", "holidays", "days off", "time off", "pto"])
def test_leave_words_search_the_paid_leave_policy(words):
    assert "congés payés" in glossary.expand(f"Quelle est la règle pour les {words} ?")


class Turn:
    clarified = False
    refused = False


@pytest.mark.parametrize(
    "message",
    [
        "Je voulais dire vacances",
        "Non, je voulais dire les congés payés",
        "I mean vacances",
        "I meant holidays",
        "Sorry, I was talking about time off",
        "Plutôt les jours off",
    ],
)
def test_a_short_correction_right_after_an_answer_is_a_follow_up(message):
    assert session.is_follow_up(message, [Turn()])


def test_a_correction_with_nothing_before_it_is_not_a_follow_up():
    assert not session.is_follow_up("Je voulais dire vacances", [])


def test_a_long_new_message_that_starts_like_a_correction_is_not_one():
    assert not session.is_follow_up("Je voulais dire bonjour à toute l'équipe et demander la météo de demain à Lille", [Turn()])


def test_our_own_rules_have_a_text_even_without_one_in_the_organisers_file():
    """A rule of ours (R17+) is not in business_rules.md: its text comes from domain.json, never a KeyError."""
    from nl2sql.retrieval import find_patterns

    kb = {"rules": dict(source.business_rules()), "domain": source.domain()}
    ours = [r for r in kb["domain"]["rules"] if r not in kb["rules"]]
    assert ours
    for r in ours:
        (text, pattern), *_ = find_patterns("Combien de jours de vacances ai-je pris ?", [r], kb)
        assert text.startswith(r) and len(text) > len(r) + 10


@pytest.mark.parametrize(
    "message, previous, rewritten",
    [
        ("I mean vacances", "How many RTT days do I have left?", "How many vacation days do I have left?"),
        ("Je voulais dire les vacances", "Combien de RTT ai-je posés en mars ?", "Combien de jours de congés payés ai-je posés en mars ?"),
        ("I meant holidays", "How many training sessions did I attend?", "How many holidays did I take?"),
    ],
)
def test_a_correction_said_with_a_synonym_is_a_good_rewriting(message, previous, rewritten):
    turns = [session.Turn(question=previous, standalone=previous, route="sql", answer="", refused=False, clarified=False)]
    assert session.problem_with(rewritten, message, turns) is None


def test_a_rewriting_that_drops_the_corrected_word_is_still_rejected():
    turns = [
        session.Turn(
            question="How many RTT days do I have left?",
            standalone="How many RTT days do I have left?",
            route="sql",
            answer="",
            refused=False,
            clarified=False,
        )
    ]
    assert session.problem_with("How many RTT days do I have left?", "I mean trainings", turns) == "loses a word of the user"
