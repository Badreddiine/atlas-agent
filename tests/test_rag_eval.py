import re

import pytest

from evaluation import rag_eval as ev
from llm import client
from rag import calibrate
from rag.search import ROLE_SCOPES, THRESHOLD
from rag.ingest import DOCS_DIR, parse

ITEMS = ev.load_questions()


def test_twenty_new_annotated_questions():
    assert len(ITEMS) == 20 and len({i["question"] for i in ITEMS}) == 20
    assert sum(not i["relevant"] for i in ITEMS) == 6
    used = {q for qs in calibrate.REGLAGE.values() for q in qs}
    used |= {q for qs in calibrate.CONTROLE.values() for _, q in qs}
    others = "".join(p.read_text(encoding="utf-8") for p in (ev.ROOT / "tests").glob("test_*.py")
                     if p.name != "test_rag_eval.py")
    for item in ITEMS:
        assert item["question"] not in used and item["question"] not in others


def test_annotations_exist_and_are_visible_to_the_role():
    for item in ITEMS:
        ev.relevant_keys(item)  # section inconnue : erreur
        assert bool(item["relevant"]) == bool(item["facts"])
        for stem, _ in item["relevant"]:
            assert parse(DOCS_DIR / f"{stem}.md")[0]["scope"] in ROLE_SCOPES[item["role"]]


def test_threshold_is_unchanged():
    assert THRESHOLD == 0.84


def test_rank_metrics():
    got = ev.rank_metrics([("a", "1"), ("b", "2")], {("b", "2")}, k=4)
    assert got == {"p1": 0.0, "pk": 0.25, "rappel": 1.0, "rr": 0.5}
    assert ev.rank_metrics([], {("b", "2")})["rr"] == 0.0


@pytest.mark.parametrize("answer, facts, expected", [
    ("Au moins 20\u202f000 MAD [1].", [["20 000"]], True),
    ("La limite est de 40%.", [["40 %"]], True),
    ("Non, jamais.", [["jamais", "non"]], True),
    ("Au moins 8 000 MAD.", [["20 000"]], False),
    ("Une pièce d\u2019identité.", [["identité"], ["domicile"]], False),
    ("Le montant est de 1 100 MAD.", [["100 MAD"]], False),
])
def test_facts(answer, facts, expected):
    assert ev.has_facts(answer, facts) is expected


def test_refusal_and_citations():
    assert ev.is_refusal("**Je ne sais pas.** Rien.") and not ev.is_refusal("Oui [2].")
    assert ev.cited_numbers("Oui [2] 【1】\n\nSources :\n- [3] x") == [1, 2]


def test_cache_and_resume_after_429(tmp_path):
    calls, waits, fail = [], [], {2: 5, 4: 900}

    def stream(messages, tools=None):
        calls.append(1)
        if len(calls) in fail:
            raise client.LLMError("Quota", fail[len(calls)])
        yield "text", "Réponse."

    def run():
        return ev.answer_questions(ITEMS[:4], "m", cache_path=tmp_path / "c.json",
                                   stream=stream, sleep=waits.append)

    assert list(run()) == ["Q01", "Q02"] and waits == [6]  # court : attend ; long : s'arrête
    fail.clear()
    assert len(run()) == 4 and len(calls) == 6
    assert len(run()) == 4 and len(calls) == 6  # tout vient du cache
