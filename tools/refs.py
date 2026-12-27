"""Références que l'utilisateur peut désigner (sans solde, RIB ni numéro de carte)."""
from database import db
from security import permissions


def accessible_refs(ctx, db_path=None):
    conn = db.connect(db_path or db.DB_PATH)
    try:
        if not permissions.valid_context(conn, ctx):
            return "Aucune."
        if ctx["role"] == "client":
            owners = [(ctx["user_id"], "Vous")]
        elif ctx["role"] == "conseiller":
            owners = [(r["id"], f"Client {r['login']} (client_id={r['id']})") for r in conn.execute(
                "SELECT u.id, u.login FROM users u JOIN advisor_clients a ON a.client_id = u.id "
                "WHERE a.advisor_id = ? ORDER BY u.id", (ctx["user_id"],))]
        else:
            owners = []
        lines = []
        for owner_id, label in owners:
            accounts = [r["ref"] for r in conn.execute(
                "SELECT ref FROM accounts WHERE owner_id = ? ORDER BY ref", (owner_id,))]
            line = f"{label} : comptes {', '.join(accounts) or 'aucun'}"
            if ctx["role"] == "client":
                cards = [f"{r['ref']} (finit par {r['last4']}, {r['status']})" for r in conn.execute(
                    "SELECT ref, last4, status FROM cards WHERE owner_id = ? ORDER BY ref",
                    (owner_id,))]
                line += f" ; cartes {', '.join(cards) or 'aucune'}"
            lines.append(line)
        return "\n".join(lines) or "Aucune."
    finally:
        conn.close()
