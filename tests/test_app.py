from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from database import db
from llm import client

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app(monkeypatch, db_path):
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setattr(client, "stream",
                        lambda messages, tools=None: iter([("text", "Bon"), ("text", "jour")]))
    return AppTest.from_file(APP, default_timeout=60).run()


def log_in(app, name, password):
    app.text_input[0].input(name)
    app.text_input[1].input(password)
    app.button[0].click().run()
    return app


def test_wrong_password_is_refused(app):
    log_in(app, "client1", "faux")
    assert app.error and "ctx" not in app.session_state


def test_chat_masks_and_logout_clears_history(app):
    log_in(app, "client1", "Demo-Client1!")
    assert app.session_state["ctx"]["role"] == "client"
    app.chat_input[0].set_value("Ma carte 4111 1111 1111 1111").run()
    assert not app.exception
    history = app.session_state["history"]
    assert [m["content"] for m in history] == ["Ma carte [CARTE ****1111]", "Bonjour"]
    app.sidebar.button[0].click().run()
    assert "ctx" not in app.session_state and "history" not in app.session_state
    assert not app.chat_message


def test_buttons_block_the_card_once(app, monkeypatch, db_path):
    def fake(messages, tools=None):
        yield "tool_calls", [{"id": "1", "name": "block_card",
                              "arguments": '{"card_ref": "CARD-1001"}'}]

    def status():
        conn = db.connect(db_path)
        try:
            return conn.execute("SELECT status FROM cards WHERE ref = ?", ("CARD-1001",)).fetchone()[0]
        finally:
            conn.close()

    monkeypatch.setattr(client, "stream", fake)
    log_in(app, "client1", "Demo-Client1!")
    app.chat_input[0].set_value("Bloque ma carte CARD-1001").run()
    button = next(b for b in app.button if b.label == "Continuer")
    button.click().run()
    app.run()  # rechargement
    assert not app.exception and status() == "ACTIVE"
    next(b for b in app.button if b.label == "Bloquer définitivement").click().run()
    app.run()
    assert status() == "BLOCKED" and "pending" not in app.session_state
    assert [m["content"] for m in app.session_state["history"]].count(
        "Carte bloquée définitivement.") == 1
