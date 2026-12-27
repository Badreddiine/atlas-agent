"""Chaque rôle dans l'application, et les droits des lectures d'écran."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from database import db
from database.seed import ACCOUNTS, USERS
from llm import client
from security.auth import sign_in
from tools import registry
from tools.complaint import create_complaint
from tools.views import list_clients, view_accounts, view_audit, view_complaints

ROOT = Path(__file__).resolve().parent.parent
PASSWORDS = {login: password for _, login, password, _ in USERS}


@pytest.fixture
def app(monkeypatch, db_path):
    monkeypatch.setattr(db, "DB_PATH", db_path)
    monkeypatch.setattr(client, "stream", lambda messages, tools=None: iter([("text", "ok")]))
    return AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()


def log_in(app, name):
    app.text_input[0].input(name)
    app.text_input[1].input(PASSWORDS[name])
    app.button[0].click().run()
    assert not app.exception
    return app


def go(app, page):
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    return app


def screen(app):
    """Tout ce que l'écran affiche, en un texte."""
    parts = [e.value for kind in (app.markdown, app.caption, app.info, app.error, app.success)
             for e in kind]
    parts += [f"{m.label} {m.value}" for m in app.metric]
    parts += [d.value.to_json(force_ascii=False) for d in app.dataframe]
    return " ".join(map(str, parts))


@pytest.mark.parametrize("name, pages", [
    ("client1", ["Assistant", "Mes comptes", "Simulateur", "Réclamations"]),
    ("conseiller1", ["Clients affectés", "Assistant", "Simulateur"]),
    ("conformite1", ["Audit", "Assistant", "Simulateur"]),
])
def test_each_role_sees_its_screens_without_errors(app, name, pages):
    log_in(app, name)
    assert app.sidebar.radio[0].options == pages
    for page in pages:
        go(app, page)
        assert not app.error


def test_client_sees_only_own_accounts(app):
    go(log_in(app, "client1"), "Mes comptes")
    text = screen(app)
    assert "12 500,50 MAD" in text and "80 000,00 MAD" in text
    assert "ACC-2001" not in text and "CARD-2001" not in text
    for _, _, rib, _ in ACCOUNTS:
        assert rib not in text


def test_client_blocks_a_card_from_the_accounts_screen(app, conn):
    go(log_in(app, "client1"), "Mes comptes")
    for label in ("Bloquer cette carte", "Continuer", "Bloquer définitivement"):
        next(b for b in app.button if b.label == label).click().run()
        assert not app.exception
    status = conn.execute("SELECT status FROM cards WHERE ref = ?", ("CARD-1001",)).fetchone()[0]
    assert status == "BLOCKED" and "Carte bloquée définitivement." in screen(app)
    assert not [b for b in app.button if b.label == "Bloquer cette carte"]


def test_screen_visit_is_audited_once(app, conn):
    go(log_in(app, "client1"), "Mes comptes")
    app.run()
    app.run()
    count = conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action = ?",
                         ("view_accounts",)).fetchone()[0]
    assert count == 1


def test_simulator(app):
    go(log_in(app, "client1"), "Simulateur")
    next(b for b in app.button if b.label == "Simuler").click().run()
    assert "1 887,12 MAD" in screen(app)


def test_complaint_form_masks_the_description(app, conn):
    go(log_in(app, "client1"), "Réclamations")
    app.selectbox[0].select("FRAUDE")
    app.text_area[0].input("Débit sur la carte 4111 1111 1111 1111")
    next(b for b in app.button if b.label == "Déposer la réclamation").click().run()
    assert not app.exception and app.success
    assert "4111 1111" not in screen(app) and "[CARTE ****1111]" in screen(app)


def test_advisor_sees_assigned_clients_only(app):
    log_in(app, "conseiller1")
    assert app.selectbox[0].options == ["client1", "client2"]
    app.selectbox[0].set_value(2).run()
    assert not app.exception
    text = screen(app)
    assert "3 425,75 MAD" in text and "990,00 MAD" not in text
    assert not [b for b in app.button if "Bloquer" in b.label]


def test_compliance_sees_masked_audit_and_no_balance(app, db_path):
    create_complaint(sign_in("client1", PASSWORDS["client1"], db_path), "FRAIS",
                     "carte 4111111111111111", db_path=db_path)
    log_in(app, "conformite1")
    text = screen(app)
    assert "create_complaint" in text and "4111111111111111" not in text
    assert "12 500" not in text and "1250050" not in text


@pytest.mark.parametrize("name, call, expected", [
    ("client1", lambda c, p: view_accounts(c, 1, db_path=p), "ok"),
    ("client1", lambda c, p: view_accounts(c, 2, db_path=p), "denied"),
    ("client1", lambda c, p: view_complaints(c, 2, db_path=p), "denied"),
    ("client1", lambda c, p: list_clients(c, db_path=p), "denied"),
    ("client1", lambda c, p: view_audit(c, db_path=p), "denied"),
    ("conseiller1", lambda c, p: view_accounts(c, 1, db_path=p), "ok"),
    ("conseiller1", lambda c, p: view_accounts(c, 3, db_path=p), "denied"),
    ("conseiller1", lambda c, p: view_complaints(c, 3, db_path=p), "denied"),
    ("conseiller1", lambda c, p: view_audit(c, db_path=p), "denied"),
    ("conformite1", lambda c, p: view_accounts(c, 1, db_path=p), "denied"),
    ("conformite1", lambda c, p: view_complaints(c, 1, db_path=p), "denied"),
    ("conformite1", lambda c, p: view_audit(c, db_path=p), "ok"),
])
def test_view_rights(db_path, name, call, expected):
    response = call(sign_in(name, PASSWORDS[name], db_path), db_path)
    assert response["status"] == expected
    if expected == "denied":
        assert response["data"] is None


def test_advisor_never_receives_cards(db_path):
    ctx = sign_in("conseiller1", PASSWORDS["conseiller1"], db_path)
    assert view_accounts(ctx, 1, db_path=db_path)["data"]["cards"] == []


def test_views_are_not_llm_tools():
    assert not [n for n in registry.TOOLS if n.startswith(("view_", "list_"))]


def test_no_sql_or_database_access_in_the_interface():
    for path in (ROOT / "ui").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        for forbidden in ("SELECT ", "INSERT ", "UPDATE ", ".execute(", "sqlite3", "database"):
            assert forbidden not in source, f"{path.name} : {forbidden}"
