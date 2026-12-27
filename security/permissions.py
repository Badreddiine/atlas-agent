"""Droits, refus par défaut : ce qui n'est pas listé ici est interdit."""

PERMISSIONS = {
    "get_account_balance": {"client", "conseiller"},
    "simulate_loan": {"client", "conseiller", "conformite"},
    "block_card": {"client"},
    "confirm_block": {"client"},  # boutons de l'interface seulement
    "cancel_block": {"client"},
    # Lectures des écrans (tools/views.py)
    "view_accounts": {"client", "conseiller"},
    "view_complaints": {"client", "conseiller"},
    "list_clients": {"conseiller"},
    "view_audit": {"conformite"},
    "create_complaint": {"client", "conseiller"},
}


def valid_context(conn, ctx):
    """Le contexte doit être complet et correspondre à un utilisateur réel avec ce rôle."""
    if not isinstance(ctx, dict) or set(ctx) != {"user_id", "role", "session_id"}:
        return False
    if not ctx["session_id"]:
        return False
    row = conn.execute("SELECT role FROM users WHERE id = ?", (ctx["user_id"],)).fetchone()
    return row is not None and row["role"] == ctx["role"]


def role_allows(role, action):
    return role in PERMISSIONS.get(action, set())


def can_access_client(conn, ctx, client_id):
    """Un client : lui-même. Un conseiller : ses clients affectés. Les autres : personne."""
    if ctx["role"] == "client":
        return ctx["user_id"] == client_id
    if ctx["role"] == "conseiller":
        return conn.execute(
            "SELECT 1 FROM advisor_clients WHERE advisor_id = ? AND client_id = ?",
            (ctx["user_id"], client_id),
        ).fetchone() is not None
    return False
