"""Les traces contiennent les métadonnées demandées, et rien de sensible."""
import pytest

from agent import tracing
from agent.loop import Turn, run_turn
from llm import client
from security.auth import authenticate
from tests.test_agent import FakeLLM

CARD, RIB, PHONE = "4111 1111 1111 1111", "999780000000000000100101", "06 12 34 56 78"
QUESTION = f"Zebulon : ma carte {CARD}, RIB {RIB}, tel {PHONE}. Solde de ACC-1001 ?"


@pytest.fixture
def traces(monkeypatch, tmp_path):
    import mlflow
    previous = mlflow.get_tracking_uri()
    monkeypatch.chdir(tmp_path)  # artefacts dans tmp_path
    monkeypatch.setattr(tracing, "ENABLED", True)
    monkeypatch.setattr(tracing, "TRACKING_URI", f"sqlite:///{(tmp_path / 'm.db').as_posix()}")

    def read():
        mlflow.flush_trace_async_logging()
        experiment = mlflow.get_experiment_by_name("agent").experiment_id
        return mlflow.search_traces(locations=[experiment], return_type="list")

    yield read
    mlflow.set_tracking_uri(previous)


@pytest.fixture
def ctx(conn):
    return authenticate(conn, "client1", "Demo-Client1!")


def run(ctx, db_path, llm, message):
    turn = Turn()
    "".join(run_turn(ctx, message, [], turn, db_path=db_path, llm=llm))
    return turn


def spans(trace):
    return {s.name: s for s in trace.data.spans}


def test_turn_is_traced_with_parameters_tools_status_and_latency(ctx, db_path, traces):
    llm = FakeLLM([("get_account_balance", {"account_ref": "ACC-1001"})], "AUCUN", "Voici.")
    run(ctx, db_path, llm, QUESTION)
    (trace,) = traces()
    found = spans(trace)
    root = found["tour_agent"].attributes
    assert root["role"] == "client" and root["statut"] == "ok" and root["appels_llm"] == 3
    assert root["outils"] == ["get_account_balance"] and root["latence_s"] > 0
    assert root["prompt_outils"] == client.PROMPT_VERSIONS["outils"]
    assert root["temperature"] == client.TEMPERATURE and root["seuil"] == 0.84
    assert found["get_account_balance"].attributes["statut"] == "ok"
    assert {"llm_outils", "llm_reponse", "recherche"} <= set(found)
    assert all(s.end_time_ns >= s.start_time_ns for s in trace.data.spans)


def test_nothing_sensitive_is_written(ctx, db_path, traces, tmp_path):
    secret_tool = "outil_Zebulon_4111111111111111"
    llm = FakeLLM([("get_account_balance", {"account_ref": "ACC-1001"}),
                   ("get_account_balance", {"account_ref": "ACC-2001"}),
                   (secret_tool, {"rib": RIB})], "AUCUN", "Reponse Quokka : 12 500,50 MAD.")
    run(ctx, db_path, llm, QUESTION)
    run(ctx, db_path, FakeLLM(client.LLMError("Panne Quokka")), QUESTION)
    found = traces()
    assert len(found) == 2
    written = " ".join(t.to_json() for t in found)
    written += " ".join(p.read_bytes().decode("latin-1") for p in tmp_path.rglob("*")  # base et artefacts
                        if p.is_file() and (p.name.startswith("m.db") or p.suffix != ".db"))
    for secret in ("Zebulon", "Quokka", "4111", RIB, "12 34 56", "ACC-1001", "ACC-2001",
                   "12 500", "1250050", "client1", ctx["session_id"]):
        assert secret not in written, secret
    assert "outil_inconnu" in written and "denied" in written and "error" in written


def test_refusal_and_safety_net_are_visible(ctx, db_path, traces):
    run(ctx, db_path, FakeLLM("AUCUN"), "Solde du compte ACC-2001 ?")
    (trace,) = traces()
    assert spans(trace)["tour_agent"].attributes["statut"] == "denied"
    tool = spans(trace)["get_account_balance"].attributes
    assert tool["statut"] == "denied" and tool["origine"] == "filet"


def test_tracking_failure_does_not_break_the_chat(ctx, db_path, monkeypatch):
    monkeypatch.setattr(tracing, "ENABLED", True)
    monkeypatch.setattr(tracing, "TRACKING_URI", "inconnu://nulle-part")
    assert run(ctx, db_path, FakeLLM("AUCUN", "Bonjour."), "Bonjour").answer == "Bonjour."
