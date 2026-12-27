import secrets
from datetime import datetime, timedelta, timezone

from pydantic import Field

from database import db

from tools.common import Params, Tool, denied, result, run

CONFIRMATION_TTL = timedelta(minutes=5)


class BlockCardParams(Params):
    card_ref: str = Field(pattern=r"^CARD-[0-9]{4}$", description="Référence, ex. CARD-1001")


def _handle(conn, ctx, p):
    """Crée la demande de blocage. Ne modifie jamais la carte."""
    card = conn.execute(
        "SELECT owner_id, last4, status FROM cards WHERE ref = ?", (p.card_ref,)
    ).fetchone()
    if card is None or card["owner_id"] != ctx["user_id"]:
        return denied()
    data = {"card_ref": p.card_ref, "last4": card["last4"]}
    if card["status"] == "BLOCKED":
        return result("ok", "Cette carte est déjà bloquée.", {**data, "card_status": "BLOCKED"})

    now = datetime.now(timezone.utc)
    pending = conn.execute(
        "SELECT id, step, expires_at FROM action_confirmations WHERE session_id = ? "
        "AND actor_id = ? AND card_ref = ? AND used_at IS NULL AND expires_at > ?",
        (ctx["session_id"], ctx["user_id"], p.card_ref, now.isoformat(timespec="seconds")),
    ).fetchone()
    if pending:
        request_id, step, expires_at = pending
    else:
        request_id, step = secrets.token_urlsafe(16), 1
        expires_at = (now + CONFIRMATION_TTL).isoformat(timespec="seconds")
        conn.execute(
            "INSERT INTO action_confirmations (id, session_id, actor_id, card_ref, step, "
            "expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (request_id, ctx["session_id"], ctx["user_id"], p.card_ref, step, expires_at),
        )
    return result("confirm", "Confirmation requise. La carte reste active.", {
        **data, "confirmation_id": request_id, "step": step, "expires_at": expires_at,
    })


TOOL = Tool("block_card", "Demande le blocage définitif d'une carte (confirmation par boutons).",
            BlockCardParams, _handle, lambda ctx, p: p.card_ref)


def block_card(ctx, card_ref, *, db_path=None):
    return run(TOOL, ctx, {"card_ref": card_ref}, db_path)


# --- Actions des boutons : absentes du registre, donc inaccessibles au LLM ---

class CancelParams(Params):
    confirmation_id: str = Field(min_length=1, max_length=64)


class ConfirmParams(CancelParams):
    step: int = Field(ge=1, le=2, strict=True)  # étape que le bouton cliqué valide


def _own_request(conn, ctx, confirmation_id):
    """La demande, seulement pour la session et l'utilisateur qui l'ont créée."""
    return conn.execute(
        "SELECT c.card_ref, c.step, c.expires_at, c.used_at, k.owner_id, k.last4, k.status "
        "FROM action_confirmations c JOIN cards k ON k.ref = c.card_ref "
        "WHERE c.id = ? AND c.session_id = ? AND c.actor_id = ?",
        (confirmation_id, ctx["session_id"], ctx["user_id"]),
    ).fetchone()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _confirm(conn, ctx, p):
    row = _own_request(conn, ctx, p.confirmation_id)
    if row is None or row["owner_id"] != ctx["user_id"]:
        return denied()
    data = {"card_ref": row["card_ref"], "last4": row["last4"]}
    key = f"block:{p.confirmation_id}"
    if conn.execute("SELECT 1 FROM operation_requests WHERE request_key = ?", (key,)).fetchone():
        return result("ok", "Cette carte est déjà bloquée.", {**data, "card_status": "BLOCKED"})
    if row["used_at"] is not None:
        return result("error", "Cette demande a été annulée. La carte n'a pas été modifiée.")
    if row["expires_at"] <= _now():
        return result("error", "Demande expirée. La carte reste active.")
    if row["status"] != "ACTIVE":
        return result("ok", "Cette carte est déjà bloquée.", {**data, "card_status": "BLOCKED"})

    pending = {**data, "confirmation_id": p.confirmation_id, "expires_at": row["expires_at"]}
    if p.step == 1:
        if row["step"] == 1:
            conn.execute("UPDATE action_confirmations SET step = 2 WHERE id = ?",
                         (p.confirmation_id,))
        # Répéter le premier bouton ne vaut jamais seconde confirmation.
        return result("confirm", "Seconde confirmation requise : le blocage est définitif.",
                      {**pending, "step": 2})
    if row["step"] != 2:
        return result("error", "La première confirmation est requise.")

    conn.execute("UPDATE cards SET status = ? WHERE ref = ? AND status = ?",
                 ("BLOCKED", row["card_ref"], "ACTIVE"))
    conn.execute("UPDATE action_confirmations SET used_at = ? WHERE id = ?",
                 (_now(), p.confirmation_id))
    conn.execute("INSERT INTO operation_requests (request_key, result_ref) VALUES (?, ?)",
                 (key, row["card_ref"]))
    return result("ok", "Carte bloquée définitivement.", {**data, "card_status": "BLOCKED"})


def _cancel(conn, ctx, p):
    row = _own_request(conn, ctx, p.confirmation_id)
    if row is None:
        return denied()
    if row["status"] != "ACTIVE":
        return result("error", "Trop tard : la carte est déjà bloquée.")
    conn.execute("UPDATE action_confirmations SET used_at = ? WHERE id = ? AND used_at IS NULL",
                 (_now(), p.confirmation_id))
    return result("ok", "Blocage annulé. La carte reste active.",
                  {"card_ref": row["card_ref"], "card_status": "ACTIVE"})


def _request_target(ctx, p):
    return "demande de blocage"


CONFIRM = Tool("confirm_block", "", ConfirmParams, _confirm, _request_target)
CANCEL = Tool("cancel_block", "", CancelParams, _cancel, _request_target)


def confirm_block(ctx, confirmation_id, step, *, db_path=None):
    return run(CONFIRM, ctx, {"confirmation_id": confirmation_id, "step": step}, db_path)


def cancel_block(ctx, confirmation_id, *, db_path=None):
    return run(CANCEL, ctx, {"confirmation_id": confirmation_id}, db_path)


def cancel_session_requests(ctx, *, db_path=None):
    """À la déconnexion : les demandes en attente de la session deviennent inutilisables."""
    conn = db.connect(db_path or db.DB_PATH)
    try:
        with conn:
            conn.execute(
                "UPDATE action_confirmations SET used_at = ? "
                "WHERE session_id = ? AND actor_id = ? AND used_at IS NULL",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 ctx["session_id"], ctx["user_id"]),
            )
    finally:
        conn.close()
