import hashlib
import json
import secrets
from typing import Literal

from pydantic import Field

from security.masking import mask
from security.permissions import can_access_client
from tools.common import Params, Tool, denied, result, run


class ComplaintParams(Params):
    categorie: Literal["FRAUDE", "FRAIS", "CARTE", "CREDIT", "COMPTE", "AUTRE"]
    description: str = Field(min_length=1, max_length=2000)
    client_id: int | None = Field(
        default=None, ge=1, le=1_000_000_000, strict=True,
        description="Réservé au conseiller : client concerné",
    )


def _client_id(ctx, p):
    if p.client_id is None and ctx["role"] == "client":
        return ctx["user_id"]
    return p.client_id


def _handle(conn, ctx, p):
    client_id = _client_id(ctx, p)
    if client_id is None:
        return result("error", "Précisez le client concerné (client_id).")
    if not can_access_client(conn, ctx, client_id):
        return denied()

    description = mask(p.description)
    # Même demande dans la même session : on renvoie le dossier existant.
    key = hashlib.sha256(json.dumps(
        [ctx["session_id"], client_id, p.categorie, description]).encode()).hexdigest()
    existing = conn.execute(
        "SELECT result_ref FROM operation_requests WHERE request_key = ?", (key,)
    ).fetchone()
    if existing:
        ref = existing["result_ref"]
        message = "Cette réclamation est déjà enregistrée."
    else:
        ref = f"REC-{secrets.token_hex(4).upper()}"
        conn.execute(
            "INSERT INTO complaints (ref, client_id, category, description, status, created_by) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (ref, client_id, p.categorie, description, "OUVERTE", ctx["user_id"]),
        )
        conn.execute(
            "INSERT INTO operation_requests (request_key, result_ref) VALUES (?, ?)", (key, ref)
        )
        message = "Réclamation enregistrée."
    return result("ok", message, {"complaint_ref": ref, "complaint_status": "OUVERTE"})


TOOL = Tool("create_complaint", "Ouvre une réclamation.", ComplaintParams, _handle,
            lambda ctx, p: f"client:{_client_id(ctx, p)}")


def create_complaint(ctx, categorie, description, client_id=None, *, db_path=None):
    args = {"categorie": categorie, "description": description, "client_id": client_id}
    return run(TOOL, ctx, args, db_path)
