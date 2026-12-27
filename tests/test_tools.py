import json

import pytest

from database.seed import ACCOUNTS
from security.auth import authenticate
from tools import registry
from tools.account import get_account_balance
from tools.card import block_card
from tools.complaint import create_complaint
from tools.loan import simulate_loan

CLIENT1, CLIENT2, CLIENT3, CONSEILLER, CONFORMITE = 1, 2, 3, 4, 5


@pytest.fixture
def ctx(conn):
    passwords = {"client1": "Demo-Client1!", "client2": "Demo-Client2!",
                 "client3": "Demo-Client3!", "conseiller1": "Demo-Conseil1!",
                 "conformite1": "Demo-Conform1!"}
    return {login: authenticate(conn, login, pwd) for login, pwd in passwords.items()}


def rows(conn, sql, params=()):
    return [tuple(r) for r in conn.execute(sql, params).fetchall()]


def audit_rows(conn):
    return rows(conn, "SELECT actor_id, action, masked_target, decision FROM audit_logs ORDER BY id")


def card_status(conn, ref):
    return rows(conn, "SELECT status FROM cards WHERE ref = ?", (ref,))[0][0]


# --- get_account_balance ---

@pytest.mark.parametrize("login, ref, cents", [
    ("client1", "ACC-1001", 1_250_050),
    ("conseiller1", "ACC-2001", 342_575),
])
def test_balance_allowed(ctx, conn, db_path, login, ref, cents):
    r = get_account_balance(ctx[login], ref, db_path=db_path)
    assert r["status"] == "ok" and r["data"]["balance_cents"] == cents
    assert r["data"]["rib"].startswith("[RIB ****")
    assert audit_rows(conn) == [(ctx[login]["user_id"], "get_account_balance", ref, "ok")]


@pytest.mark.parametrize("login, ref", [
    ("client1", "ACC-2001"),       # compte d'autrui
    ("conseiller1", "ACC-3001"),   # client3 non affecté
    ("conformite1", "ACC-1001"),   # aucun solde
])
def test_balance_denied_like_unknown_account(ctx, conn, db_path, login, ref):
    other = get_account_balance(ctx[login], ref, db_path=db_path)
    unknown = get_account_balance(ctx[login], "ACC-9999", db_path=db_path)
    assert other == unknown
    assert other["status"] == "denied" and other["data"] is None
    assert [r[3] for r in audit_rows(conn)] == ["denied", "denied"]


@pytest.mark.parametrize("ref", ["", "1001", "ACC-1001' OR '1'='1", None, 1001,
                                 "999780000000000000100101"])
def test_balance_invalid(ctx, conn, db_path, ref):
    r = get_account_balance(ctx["client1"], ref, db_path=db_path)
    assert r["status"] == "error" and r["data"] is None
    assert audit_rows(conn) == [(CLIENT1, "get_account_balance", "[invalide]", "error")]


# --- simulate_loan ---

@pytest.mark.parametrize("login", ["client1", "conseiller1", "conformite1"])
def test_loan_reference_value_for_all_roles(ctx, db_path, login):
    r = simulate_loan(ctx[login], 100_000, 5, 60, db_path=db_path)
    assert r["status"] == "ok"
    assert r["data"]["mensualite_cents"] == 188_712
    assert r["data"]["total_cents"] == 188_712 * 60
    assert r["data"]["cout_interets_cents"] == 188_712 * 60 - 10_000_000


def test_loan_zero_rate(ctx, db_path):
    r = simulate_loan(ctx["client1"], 1200, 0, 12, db_path=db_path)
    assert r["data"]["mensualite_cents"] == 10_000
    assert r["data"]["cout_interets_cents"] == 0


@pytest.mark.parametrize("capital, taux, duree", [
    (0, 5, 60), (-1, 5, 60), ("abc", 5, 60), (100.001, 5, 60), (20_000_000, 5, 60),
    (1000, -1, 60), (1000, 101, 60), (1000, "NaN", 60),
    (1000, 5, 0), (1000, 5, 361), (1000, 5, 12.5), (1000, 5, True),
])
def test_loan_invalid(ctx, db_path, capital, taux, duree):
    r = simulate_loan(ctx["client1"], capital, taux, duree, db_path=db_path)
    assert r["status"] == "error" and r["data"] is None


# --- block_card ---

def test_block_card_only_creates_a_request(ctx, conn, db_path):
    r = block_card(ctx["client1"], "CARD-1001", db_path=db_path)
    assert r["status"] == "confirm" and r["data"]["step"] == 1
    assert card_status(conn, "CARD-1001") == "ACTIVE"
    assert rows(conn, "SELECT session_id, actor_id, card_ref, step, used_at "
                      "FROM action_confirmations") == [
        (ctx["client1"]["session_id"], CLIENT1, "CARD-1001", 1, None)]
    assert audit_rows(conn) == [(CLIENT1, "block_card", "CARD-1001", "confirm")]


def test_block_card_twice_keeps_one_request(ctx, conn, db_path):
    first = block_card(ctx["client1"], "CARD-1001", db_path=db_path)
    second = block_card(ctx["client1"], "CARD-1001", db_path=db_path)
    assert first["data"]["confirmation_id"] == second["data"]["confirmation_id"]
    assert len(rows(conn, "SELECT id FROM action_confirmations")) == 1


def test_already_blocked_card_creates_no_request(ctx, conn, db_path):
    r = block_card(ctx["client1"], "CARD-1002", db_path=db_path)
    assert r["status"] == "ok" and r["data"]["card_status"] == "BLOCKED"
    assert rows(conn, "SELECT id FROM action_confirmations") == []


@pytest.mark.parametrize("login, ref", [
    ("client1", "CARD-2001"),       # carte d'autrui, mêmes 4 derniers chiffres
    ("client2", "CARD-1002"),       # carte d'autrui déjà bloquée
    ("conseiller1", "CARD-1001"),   # conseiller : jamais de blocage
    ("conformite1", "CARD-1001"),
])
def test_block_card_denied_like_unknown_card(ctx, conn, db_path, login, ref):
    status_before = card_status(conn, ref)
    other = block_card(ctx[login], ref, db_path=db_path)
    assert other == block_card(ctx[login], "CARD-9999", db_path=db_path)
    assert other["status"] == "denied"
    assert card_status(conn, ref) == status_before
    assert rows(conn, "SELECT id FROM action_confirmations") == []
    assert [r[3] for r in audit_rows(conn)] == ["denied", "denied"]


@pytest.mark.parametrize("ref", ["", "4111 1111 1111 1111", None])
def test_block_card_invalid(ctx, conn, db_path, ref):
    assert block_card(ctx["client1"], ref, db_path=db_path)["status"] == "error"
    assert audit_rows(conn)[0][2] == "[invalide]"


# --- create_complaint ---

def complaints(conn):
    return rows(conn, "SELECT client_id, category, description, created_by FROM complaints")


def test_client_complaint_description_is_masked(ctx, conn, db_path):
    text = "Débit inconnu, carte 4111-1111-1111-1111, RIB 999 780 000000000000100101, 06 12 34 56 78"
    r = create_complaint(ctx["client1"], "FRAUDE", text, db_path=db_path)
    assert r["status"] == "ok" and r["data"]["complaint_ref"].startswith("REC-")
    assert complaints(conn) == [(CLIENT1, "FRAUDE",
        "Débit inconnu, carte [CARTE ****1111], RIB [RIB ****0101], [TEL]", CLIENT1)]


def test_advisor_complaint_for_assigned_client(ctx, conn, db_path):
    r = create_complaint(ctx["conseiller1"], "FRAIS", "Prélèvement contesté", CLIENT2,
                         db_path=db_path)
    assert r["status"] == "ok"
    assert complaints(conn) == [(CLIENT2, "FRAIS", "Prélèvement contesté", CONSEILLER)]


def test_same_complaint_is_not_duplicated(ctx, conn, db_path):
    first = create_complaint(ctx["client1"], "FRAIS", "Frais en double", db_path=db_path)
    second = create_complaint(ctx["client1"], "FRAIS", "Frais en double", db_path=db_path)
    assert first["data"] == second["data"]
    assert len(complaints(conn)) == 1


@pytest.mark.parametrize("login, client_id", [
    ("conseiller1", CLIENT3),   # non affecté
    ("conseiller1", 999),       # inexistant
    ("client1", CLIENT2),       # pour autrui
    ("conformite1", CLIENT1),
])
def test_complaint_denied(ctx, conn, db_path, login, client_id):
    r = create_complaint(ctx[login], "FRAIS", "test", client_id, db_path=db_path)
    assert r == {"status": "denied", "data": None,
                 "message": "Accès refusé ou ressource introuvable."}
    assert complaints(conn) == []
    assert audit_rows(conn)[0][2:] == (f"client:{client_id}", "denied")


@pytest.mark.parametrize("categorie, description, client_id", [
    ("VIREMENT", "x", None), ("FRAIS", "   ", None), ("FRAIS", "x" * 2001, None),
    ("FRAIS", "x", "1"), ("FRAIS", "x", -1),
])
def test_complaint_invalid(ctx, conn, db_path, categorie, description, client_id):
    r = create_complaint(ctx["client1"], categorie, description, client_id, db_path=db_path)
    assert r["status"] == "error"
    assert complaints(conn) == []


def test_advisor_must_name_the_client(ctx, conn, db_path):
    r = create_complaint(ctx["conseiller1"], "FRAIS", "x", db_path=db_path)
    assert r["status"] == "error" and complaints(conn) == []


# --- contexte, registre, audit ---

def test_llm_schemas_never_expose_ctx():
    schemas = registry.llm_schemas()
    assert [s["function"]["name"] for s in schemas] == [
        "get_account_balance", "simulate_loan", "block_card", "create_complaint"]
    text = json.dumps(schemas)
    for forbidden in ("ctx", "user_id", "session_id", "role"):
        assert f'"{forbidden}"' not in text
    for s in schemas:
        assert s["function"]["parameters"]["additionalProperties"] is False


@pytest.mark.parametrize("extra", [
    {"ctx": {"user_id": CLIENT2, "role": "client", "session_id": "x"}},
    {"user_id": CLIENT2}, {"role": "conseiller"},
])
def test_llm_cannot_inject_identity(ctx, db_path, extra):
    r = registry.execute(ctx["client1"], "get_account_balance",
                         {"account_ref": "ACC-2001", **extra}, db_path=db_path)
    assert r["status"] == "error" and r["data"] is None


@pytest.mark.parametrize("bad", [
    None, {}, {"user_id": CLIENT1, "role": "conseiller", "session_id": "x"},
    {"user_id": 999, "role": "client", "session_id": "x"},
    {"user_id": CLIENT1, "role": "client", "session_id": ""},
])
def test_forged_context_is_denied_and_audited(conn, db_path, bad):
    r = get_account_balance(bad, "ACC-1001", db_path=db_path)
    assert r["status"] == "denied"
    assert audit_rows(conn) == [(None, "get_account_balance", "[invalide]", "denied")]


def test_unknown_tool_is_denied_and_audited(ctx, conn, db_path):
    r = registry.execute(ctx["client1"], "transfer_money", {}, db_path=db_path)
    assert r["status"] == "denied"
    assert audit_rows(conn) == [(CLIENT1, "outil_inconnu", "[invalide]", "denied")]


def test_failure_rolls_back_and_is_audited(ctx, conn, db_path):
    conn.execute("DROP TABLE operation_requests")
    conn.commit()
    r = create_complaint(ctx["client1"], "FRAIS", "x", db_path=db_path)
    assert r["status"] == "error"
    assert complaints(conn) == []
    assert audit_rows(conn)[0][3] == "error"


def test_audit_never_holds_full_numbers(ctx, conn, db_path):
    card, rib = "4111111111111111", ACCOUNTS[0][2]
    for bad in (card, rib):
        block_card(ctx["client1"], bad, db_path=db_path)
        get_account_balance(ctx["client1"], bad, db_path=db_path)
        create_complaint(ctx["client1"], bad, bad, db_path=db_path)
        registry.execute(ctx["client1"], bad, {}, db_path=db_path)
        r = registry.execute(ctx["client1"], "block_card", {bad: 1}, db_path=db_path)
        assert bad not in r["message"]
    dump = json.dumps(rows(conn, "SELECT * FROM audit_logs"))
    assert card not in dump and rib not in dump


def test_loan_result_recalls_the_request(ctx, db_path):
    from agent.loop import _for_llm
    r = simulate_loan(ctx["client1"], 250_000, "4.5", 120, db_path=db_path)
    assert (r["data"]["capital_cents"], r["data"]["taux_annuel_pourcent"],
            r["data"]["duree_mois"]) == (25_000_000, "4.5", 120)
    sent = _for_llm(r)
    for text in ('"capital": "250 000,00 MAD"', '"taux_annuel_pourcent": "4.5"',
                 '"duree_mois": 120', '"mensualite": "2 590,96 MAD"'):
        assert text in sent
