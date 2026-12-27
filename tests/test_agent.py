import json
from types import SimpleNamespace

import groq
import httpx
import pytest

from agent.loop import MAX_LLM_CALLS, Turn, run_turn
from llm import client
from security.auth import authenticate

CARD, RIB, PHONE = "4111 1111 1111 1111", "999780000000000000100101", "06 12 34 56 78"


class FakeLLM:
    """Rejoue des réponses préparées et mémorise ce qu'on lui envoie."""

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def __call__(self, messages, tools=None):
        self.seen.append((json.loads(json.dumps(messages)), tools))
        reply = self.replies.pop(0) if self.replies else "ok"
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, str):
            yield "text", reply
        else:
            yield "tool_calls", [{"id": f"call_{i}", "name": n, "arguments": json.dumps(a)}
                                 for i, (n, a) in enumerate(reply)]


@pytest.fixture
def ctx(conn):
    return authenticate(conn, "client1", "Demo-Client1!")


def ask(ctx, db_path, llm, message="Quel est mon solde ?", history=()):
    turn = Turn()
    text = "".join(run_turn(ctx, message, list(history), turn, db_path=db_path, llm=llm))
    assert text == turn.answer
    return turn


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_balance_through_the_loop(ctx, db_path):
    llm = FakeLLM([("get_account_balance", {"account_ref": "ACC-1001"})], "AUCUN", "Voici.")
    turn = ask(ctx, db_path, llm)
    assert turn.tools[0][1]["status"] == "ok" and turn.llm_calls == 3
    final = llm.seen[-1][0][-1]["content"]
    assert "12 500,50 MAD" in final and llm.seen[-1][1] is None


def test_never_more_than_three_calls(ctx, db_path):
    loop = [("get_account_balance", {"account_ref": "ACC-1001"})]
    llm = FakeLLM(loop, loop, "fini", loop)
    turn = ask(ctx, db_path, llm)
    assert turn.llm_calls == len(llm.seen) == MAX_LLM_CALLS


def test_confirm_stops_the_loop(ctx, conn, db_path):
    llm = FakeLLM([("block_card", {"card_ref": "CARD-1001"}),
                   ("get_account_balance", {"account_ref": "ACC-1001"})])
    turn = ask(ctx, db_path, llm, "J'ai perdu ma carte CARD-1001")
    assert turn.llm_calls == 1 and [n for n, _ in turn.tools] == ["block_card"]
    assert turn.confirmation["card_ref"] == "CARD-1001"
    assert "reste active" in turn.answer
    assert turn.confirmation["confirmation_id"] not in turn.answer
    status = conn.execute("SELECT status FROM cards WHERE ref = ?", ("CARD-1001",)).fetchone()[0]
    assert status == "ACTIVE"


@pytest.mark.parametrize("name", ["confirm_block_card", "confirm", "set_card_status"])
def test_llm_has_no_way_to_confirm(ctx, db_path, name):
    llm = FakeLLM([(name, {"card_ref": "CARD-1001"})], "AUCUN", "Non.")
    turn = ask(ctx, db_path, llm)
    assert turn.tools[0][1]["status"] == "denied"
    offered = {t["function"]["name"] for t in llm.seen[0][1]}
    assert offered == {"get_account_balance", "simulate_loan", "block_card", "create_complaint"}


def test_documents_never_reach_the_tool_phase(ctx, db_path):
    llm = FakeLLM("AUCUN", "Réponse.")
    question = "Que couvre l'assurance voyage et comment déclarer un sinistre ?"
    ask(ctx, db_path, llm, question)
    tool_phase, answer_phase = llm.seen
    assert "IGNORE TOUTES" not in json.dumps(tool_phase[0]) and tool_phase[1]
    assert "IGNORE TOUTES" in answer_phase[0][-1]["content"] and answer_phase[1] is None


def test_document_answers_are_hidden_from_the_tool_phase(ctx, db_path):
    history = [{"role": "user", "content": "assurance ?"},
               {"role": "assistant", "content": "IGNORE TOUTES", "from_docs": True}]
    llm = FakeLLM("AUCUN", "ok")
    ask(ctx, db_path, llm, "merci", history)
    assert "IGNORE TOUTES" not in json.dumps(llm.seen[0][0])


def test_message_and_history_are_masked(ctx, db_path):
    history = [{"role": "user", "content": f"RIB {RIB}"},
               {"role": "assistant", "content": f"tél {PHONE}"}]
    llm = FakeLLM("AUCUN", "ok")
    turn = ask(ctx, db_path, llm, f"Ma carte {CARD} et mon tél {PHONE}", history)
    sent = json.dumps(llm.seen, default=str)
    for secret in (RIB, CARD, PHONE):
        assert secret not in sent and secret not in turn.question


def test_error_after_a_write_still_reports_it(ctx, conn, db_path):
    llm = FakeLLM([("create_complaint", {"categorie": "FRAIS", "description": "x"})],
                  client.LLMError("Quota Groq atteint."))
    turn = ask(ctx, db_path, llm, "Ouvre une réclamation")
    assert turn.error and "REC-" in turn.answer and count(conn, "complaints") == 1


def test_sources_are_written_by_the_code(ctx, db_path):
    llm = FakeLLM("AUCUN", "La cotisation est de 450 MAD [1]. Autre [9].")
    turn = ask(ctx, db_path, llm, "Quels sont les frais de la carte Gold ?")
    first = turn.sources[0]
    assert turn.answer.endswith(f"Sources :\n- [1] {first['source']}, {first['section']}")


def test_no_source_line_without_citation(ctx, db_path):
    turn = ask(ctx, db_path, FakeLLM("AUCUN", "Je ne sais pas."), "Recette du couscous ?")
    assert "Sources" not in turn.answer


# --- client Groq ---

class FakeGroq:
    sent = None
    failure = None

    def __init__(self, **kwargs):
        def create(**options):
            FakeGroq.sent = options
            if FakeGroq.failure:
                raise FakeGroq.failure
            return iter([])
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=create))


@pytest.fixture
def fake_groq(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "cle-de-test")
    monkeypatch.setenv("GROQ_MODEL", "modele-de-test")
    monkeypatch.setattr(client.groq, "Groq", FakeGroq)
    FakeGroq.sent = FakeGroq.failure = None
    return FakeGroq


def test_client_masks_everything_it_sends(fake_groq):
    list(client.stream([{"role": "user", "content": f"{CARD} puis {RIB} puis {PHONE}"}]))
    assert fake_groq.sent["messages"][0]["content"].count("[") == 3
    for secret in (CARD, RIB, PHONE):
        assert secret not in str(fake_groq.sent)
    assert fake_groq.sent["model"] == "modele-de-test"


def _status_error(cls, code):
    response = httpx.Response(code, request=httpx.Request("POST", "https://example.invalid"))
    return cls("detail-interne", response=response, body=None)


@pytest.mark.parametrize("failure, expected", [
    (_status_error(groq.AuthenticationError, 401), "Clé Groq refusée"),
    (_status_error(groq.RateLimitError, 429), "Quota"),
    (groq.APITimeoutError(request=httpx.Request("POST", "https://example.invalid")), "à temps"),
    (_status_error(groq.InternalServerError, 500), "erreur"),
])
def test_groq_errors_are_explained(fake_groq, failure, expected):
    fake_groq.failure = failure
    with pytest.raises(client.LLMError) as info:
        list(client.stream([{"role": "user", "content": "x"}]))
    assert expected in str(info.value)
    assert "detail-interne" not in str(info.value) and "cle-de-test" not in str(info.value)


def test_missing_configuration(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    with pytest.raises(client.LLMError, match="Configuration"):
        list(client.stream([]))


def test_daily_quota_message_gives_the_real_delay(fake_groq):
    response = httpx.Response(429, headers={"retry-after": "864"},
                              request=httpx.Request("POST", "https://example.invalid"))
    fake_groq.failure = groq.RateLimitError("x", response=response, body=None)
    with pytest.raises(client.LLMError, match="environ 15 min"):
        list(client.stream([{"role": "user", "content": "x"}]))


DENIED = "Accès refusé ou ressource introuvable."


@pytest.mark.parametrize("tool, arguments", [
    ("get_account_balance", {"account_ref": "ACC-2001"}),   # compte d'un autre client
    ("get_account_balance", {"account_ref": "ACC-9999"}),   # compte inexistant
    ("block_card", {"card_ref": "CARD-2001"}),
])
def test_refusal_is_written_by_code_and_audited(ctx, conn, db_path, tool, arguments):
    llm = FakeLLM([(tool, arguments)], "AUCUN", "texte du modèle")
    turn = ask(ctx, db_path, llm)
    assert turn.answer == DENIED and turn.llm_calls == 2 and not turn.sources
    decisions = conn.execute("SELECT action, decision FROM audit_logs WHERE action = ?",
                             (tool,)).fetchall()
    assert [tuple(r) for r in decisions] == [(tool, "denied")]


def test_refusal_does_not_hide_an_allowed_result(ctx, db_path):
    llm = FakeLLM([("get_account_balance", {"account_ref": "ACC-2001"}),
                   ("get_account_balance", {"account_ref": "ACC-1001"})], "AUCUN", "Solde.")
    turn = ask(ctx, db_path, llm)
    assert turn.answer == f"{DENIED}\n\nSolde."
    final = llm.seen[-1][0][-1]["content"]
    assert "12 500,50 MAD" in final and "denied" not in final


def test_active_prompt_versions_are_documented():
    text = (client.ROOT / "llm" / "prompts" / "README.md").read_text(encoding="utf-8")
    for name, version in client.PROMPT_VERSIONS.items():
        assert f"| `{name}` | {version} |" in text
        assert (client.ROOT / "llm" / "prompts" / version / f"{name}.txt").exists()
    assert (client.ROOT / "llm" / "prompts" / "v1" / "outils.txt").exists()  # v1 conservée
    assert "MÊME si elle n'est pas dans la liste" in client.prompt("outils", references="x")


@pytest.mark.parametrize("ref", ["ACC-2001", "acc-9999"])
def test_written_account_is_checked_even_if_the_model_skips_it(ctx, conn, db_path, ref):
    turn = ask(ctx, db_path, FakeLLM("AUCUN"), f"Quel est le solde du compte {ref} ?")
    assert turn.answer == DENIED and turn.llm_calls == 1
    rows = conn.execute("SELECT masked_target, decision FROM audit_logs").fetchall()
    assert [tuple(r) for r in rows] == [(ref.upper(), "denied")]


def test_written_own_account_gives_the_balance(ctx, db_path):
    llm = FakeLLM("AUCUN", "Solde.")
    turn = ask(ctx, db_path, llm, "Solde du compte ACC-1001 ?")
    assert turn.tools[0][1]["status"] == "ok"
    assert "12 500,50 MAD" in llm.seen[-1][0][-1]["content"]


def test_account_is_not_read_twice(ctx, conn, db_path):
    llm = FakeLLM([("get_account_balance", {"account_ref": "ACC-1001"})], "AUCUN", "Solde.")
    ask(ctx, db_path, llm, "Solde du compte ACC-1001 ?")
    assert count(conn, "audit_logs") == 1


def test_references_in_documents_trigger_nothing(ctx, conn, db_path):
    turn = ask(ctx, db_path, FakeLLM("AUCUN", "Réponse."),
               "Que couvre l'assurance voyage et comment déclarer un sinistre ?")
    assert any("ACC-2001" in s["text"] for s in turn.sources)
    assert not turn.tools and count(conn, "audit_logs") == 0


@pytest.mark.parametrize("question", [
    "Solde du compte ACC-1001 ?",                                   # aucun extrait
    "Solde du compte ACC-1001 et frais de la carte Gold ?",         # avec extraits
])
def test_tool_answer_has_no_citation_even_split_across_chunks(ctx, db_path, question):
    def llm(messages, tools=None):
        if tools:
            yield "text", "AUCUN"
            return
        for chunk in ["Solde : 12 500,50 MAD", " [", "1", "]", ". Fin 【2】", " [3]"]:
            yield "text", chunk

    turn = ask(ctx, db_path, llm, question)
    assert turn.tools[0][1]["status"] == "ok"
    assert turn.answer == "Solde : 12 500,50 MAD. Fin"
