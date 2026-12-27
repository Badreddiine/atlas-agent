import json
import threading

import pytest

from security.auth import authenticate
from tools import registry
from tools.card import block_card, cancel_block, cancel_session_requests, confirm_block


def login(conn, name="client1", password="Demo-Client1!"):
    return authenticate(conn, name, password)


@pytest.fixture
def ctx(conn):
    return login(conn)


@pytest.fixture
def request_id(ctx, db_path):
    return block_card(ctx, "CARD-1001", db_path=db_path)["data"]["confirmation_id"]


def one(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def status(conn):
    return one(conn, "SELECT status FROM cards WHERE ref = ?", ("CARD-1001",))


def test_two_confirmations_block_the_card(ctx, conn, db_path, request_id):
    first = confirm_block(ctx, request_id, 1, db_path=db_path)
    assert first["status"] == "confirm" and first["data"]["step"] == 2
    assert status(conn) == "ACTIVE"
    second = confirm_block(ctx, request_id, 2, db_path=db_path)
    assert second["status"] == "ok" and status(conn) == "BLOCKED"
    logged = conn.execute("SELECT action, masked_target, decision FROM audit_logs "
                          "ORDER BY id DESC LIMIT 1").fetchone()
    assert tuple(logged) == ("confirm_block", "CARD-1001", "ok")


def test_second_step_cannot_come_first(ctx, conn, db_path, request_id):
    assert confirm_block(ctx, request_id, 2, db_path=db_path)["status"] == "error"
    assert status(conn) == "ACTIVE"


def test_repeating_first_button_never_blocks(ctx, conn, db_path, request_id):
    for _ in range(5):
        assert confirm_block(ctx, request_id, 1, db_path=db_path)["status"] == "confirm"
    assert status(conn) == "ACTIVE"


def test_repeating_second_button_runs_once(ctx, conn, db_path, request_id):
    confirm_block(ctx, request_id, 1, db_path=db_path)
    confirm_block(ctx, request_id, 2, db_path=db_path)
    used_at = one(conn, "SELECT used_at FROM action_confirmations")
    again = confirm_block(ctx, request_id, 2, db_path=db_path)
    assert again["status"] == "ok" and "déjà bloquée" in again["message"]
    assert one(conn, "SELECT COUNT(*) FROM operation_requests") == 1
    assert one(conn, "SELECT used_at FROM action_confirmations") == used_at


def test_concurrent_second_confirmations_run_once(ctx, conn, db_path, request_id):
    confirm_block(ctx, request_id, 1, db_path=db_path)
    messages = []
    threads = [threading.Thread(target=lambda: messages.append(
        confirm_block(ctx, request_id, 2, db_path=db_path)["message"])) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert messages.count("Carte bloquée définitivement.") == 1
    assert one(conn, "SELECT COUNT(*) FROM operation_requests") == 1


@pytest.mark.parametrize("steps_before", [0, 1])
def test_cancel_keeps_the_card_active(ctx, conn, db_path, request_id, steps_before):
    if steps_before:
        confirm_block(ctx, request_id, 1, db_path=db_path)
    assert cancel_block(ctx, request_id, db_path=db_path)["status"] == "ok"
    for step in (1, 2):
        assert confirm_block(ctx, request_id, step, db_path=db_path)["status"] == "error"
    assert status(conn) == "ACTIVE"


@pytest.mark.parametrize("steps_before", [0, 1])
def test_expired_request_is_refused(ctx, conn, db_path, request_id, steps_before):
    if steps_before:
        confirm_block(ctx, request_id, 1, db_path=db_path)
    conn.execute("UPDATE action_confirmations SET expires_at = ?", ("2000-01-01T00:00:00+00:00",))
    conn.commit()
    r = confirm_block(ctx, request_id, steps_before + 1, db_path=db_path)
    assert r["status"] == "error" and "expirée" in r["message"]
    assert status(conn) == "ACTIVE"


@pytest.mark.parametrize("name, password", [
    ("client1", "Demo-Client1!"),       # même client, autre session
    ("client2", "Demo-Client2!"),
    ("conseiller1", "Demo-Conseil1!"),
    ("conformite1", "Demo-Conform1!"),
])
def test_other_session_is_denied(ctx, conn, db_path, request_id, name, password):
    other = login(conn, name, password)
    confirm_block(ctx, request_id, 1, db_path=db_path)
    response = confirm_block(other, request_id, 2, db_path=db_path)
    assert response == confirm_block(other, "inconnue", 2, db_path=db_path)
    assert response["status"] == "denied"
    assert cancel_block(other, request_id, db_path=db_path)["status"] == "denied"
    assert status(conn) == "ACTIVE"
    assert one(conn, "SELECT used_at FROM action_confirmations") is None


def test_ownership_is_checked_again(ctx, conn, db_path, request_id):
    confirm_block(ctx, request_id, 1, db_path=db_path)
    conn.execute("UPDATE cards SET owner_id = ? WHERE ref = ?", (2, "CARD-1001"))
    conn.commit()
    assert confirm_block(ctx, request_id, 2, db_path=db_path)["status"] == "denied"
    assert status(conn) == "ACTIVE"


def test_logout_invalidates_the_request(ctx, conn, db_path, request_id):
    confirm_block(ctx, request_id, 1, db_path=db_path)
    cancel_session_requests(ctx, db_path=db_path)
    assert confirm_block(ctx, request_id, 2, db_path=db_path)["status"] == "error"
    assert status(conn) == "ACTIVE"


def test_block_is_rolled_back_if_audit_fails(ctx, conn, db_path, request_id):
    confirm_block(ctx, request_id, 1, db_path=db_path)
    conn.execute("CREATE TRIGGER audit_down BEFORE INSERT ON audit_logs "
                 "BEGIN SELECT RAISE(ABORT, 'panne'); END")
    conn.commit()
    assert confirm_block(ctx, request_id, 2, db_path=db_path)["status"] == "error"
    assert status(conn) == "ACTIVE"
    assert one(conn, "SELECT used_at FROM action_confirmations") is None
    assert one(conn, "SELECT COUNT(*) FROM operation_requests") == 0


def test_llm_cannot_reach_the_buttons(ctx, conn, db_path, request_id):
    assert not {"confirm_block", "cancel_block"} & set(registry.TOOLS)
    assert "confirm_block" not in json.dumps(registry.llm_schemas())
    for step in (1, 2):
        r = registry.execute(ctx, "confirm_block",
                             {"confirmation_id": request_id, "step": step}, db_path=db_path)
        assert r["status"] == "denied"
    assert status(conn) == "ACTIVE"
