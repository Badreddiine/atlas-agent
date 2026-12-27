import pytest

from agent.loop import retrieve, search_queries
from rag.search import document_sections

GOLD = "Quels sont les frais de la carte Gold ?"
HISTORY = [{"role": "user", "content": GOLD}, {"role": "assistant", "content": "450 MAD"}]


@pytest.mark.parametrize("question", ["et son plafond ?", "Et pour la Platinum ?",
                                      "Quelles sont ses conditions ?"])
def test_follow_up_takes_the_previous_subject(question):
    assert search_queries(question, HISTORY) == [question, f"{GOLD} {question}"]


@pytest.mark.parametrize("question", [
    "Quelle est la recette du couscous ?", "Quel temps fera-t-il demain à Casablanca ?",
    "Comment déposer une réclamation ?",
])
def test_new_subject_is_searched_alone(question):
    assert search_queries(question, HISTORY) == [question]


def test_chain_of_follow_ups_keeps_the_subject():
    history = HISTORY + [{"role": "user", "content": "et son plafond ?"}]
    assert search_queries("et ses conditions ?", history)[1] == f"{GOLD} et ses conditions ?"


def test_follow_up_without_history():
    assert search_queries("et son plafond ?", []) == ["et son plafond ?"]


@pytest.mark.parametrize("question, expected", [
    ("et son plafond ?", "carte Atlas Gold"),
    ("Et pour la Platinum ?", "carte Atlas Platinum"),
])
def test_follow_up_finds_the_right_document(question, expected):
    found = retrieve(question, HISTORY, "client")
    assert any(expected in s["source"] for s in found), [s["source"] for s in found]


def test_follow_up_keeps_the_platinum_fee_section():
    found = retrieve("Et pour la Platinum ?", HISTORY, "client")
    assert any("Platinum" in s["source"] and s["section"] == "Tarif" for s in found)


def test_follow_up_gets_the_whole_sheet():
    found = retrieve("Et pour la Platinum ?", HISTORY, "client")
    sections = {s["section"] for s in found if s["source"].startswith("Fiche produit : carte Atlas Platinum")}
    assert sections == {"Présentation", "Tarif", "Plafonds", "Conditions"}


@pytest.mark.parametrize("role", ["client", "admin"])
def test_whole_document_respects_the_role(role):
    source = "Guide conseiller : instruction d'un crédit (v2026.1)"
    assert document_sections(source, role, 1.0) == []
    assert document_sections(source, "conseiller", 1.0)
