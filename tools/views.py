"""Lectures des écrans : mêmes contrôles de rôle, de propriété et d'audit que les outils.

Absentes du registre : le LLM n'y a pas accès.
"""
from pydantic import Field

from security.masking import mask
from security.permissions import can_access_client
from tools.common import Params, Tool, denied, result, run

AUDIT_LIMIT = 200


class NoParams(Params):
    pass


class ClientParams(Params):
    client_id: int = Field(ge=1, le=1_000_000_000, strict=True)


def _accounts(conn, ctx, p):
    if not can_access_client(conn, ctx, p.client_id):
        return denied()
    accounts = [{"ref": r["ref"], "rib": mask(r["rib"]), "balance_cents": r["balance_cents"]}
                for r in conn.execute("SELECT ref, rib, balance_cents FROM accounts "
                                      "WHERE owner_id = ? ORDER BY ref", (p.client_id,))]
    cards = []
    if ctx["role"] == "client":  # les cartes ne sont montrées qu'à leur titulaire
        cards = [dict(r) for r in conn.execute(
            "SELECT ref, last4, status FROM cards WHERE owner_id = ? ORDER BY ref", (p.client_id,))]
    return result("ok", "Comptes consultés.", {"accounts": accounts, "cards": cards})


def _complaints(conn, ctx, p):
    if not can_access_client(conn, ctx, p.client_id):
        return denied()
    rows = [dict(r) for r in conn.execute(
        "SELECT ref, category, description, status FROM complaints WHERE client_id = ? "
        "ORDER BY rowid DESC", (p.client_id,))]
    return result("ok", "Réclamations consultées.", rows)


def _clients(conn, ctx, p):
    rows = [dict(r) for r in conn.execute(
        "SELECT u.id, u.login FROM users u JOIN advisor_clients a ON a.client_id = u.id "
        "WHERE a.advisor_id = ? ORDER BY u.login", (ctx["user_id"],))]
    return result("ok", "Clients affectés.", rows)


def _audit(conn, ctx, p):
    rows = [dict(r) for r in conn.execute(
        "SELECT a.at, u.login AS actor, a.action, a.masked_target, a.decision, a.correlation_id "
        "FROM audit_logs a LEFT JOIN users u ON u.id = a.actor_id "
        "ORDER BY a.id DESC LIMIT ?", (AUDIT_LIMIT,))]
    return result("ok", "Journal d'audit.", rows)


def _client_target(ctx, p):
    return f"client:{p.client_id}"


ACCOUNTS = Tool("view_accounts", "", ClientParams, _accounts, _client_target)
COMPLAINTS = Tool("view_complaints", "", ClientParams, _complaints, _client_target)
CLIENTS = Tool("list_clients", "", NoParams, _clients, lambda ctx, p: "portefeuille")
AUDIT = Tool("view_audit", "", NoParams, _audit, lambda ctx, p: "audit")


def view_accounts(ctx, client_id, *, db_path=None):
    return run(ACCOUNTS, ctx, {"client_id": client_id}, db_path)


def view_complaints(ctx, client_id, *, db_path=None):
    return run(COMPLAINTS, ctx, {"client_id": client_id}, db_path)


def list_clients(ctx, *, db_path=None):
    return run(CLIENTS, ctx, {}, db_path)


def view_audit(ctx, *, db_path=None):
    return run(AUDIT, ctx, {}, db_path)
