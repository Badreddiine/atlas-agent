"""Déroulé commun des outils : contexte, rôle, validation, exécution, audit."""
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ConfigDict, ValidationError

from database import db
from security import audit, permissions
from security.masking import mask


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: type[Params]
    handler: Callable  # (conn, ctx, params) -> résultat
    target: Callable   # (ctx, params) -> référence à inscrire dans l'audit


def result(status, message, data=None):
    return {"status": status, "data": data, "message": message}


def money(cents):
    return f"{cents // 100:,}".replace(",", " ") + f",{cents % 100:02d} MAD"


# Réponse unique : ne dit jamais si la ressource existe.
def denied():
    return result("denied", "Accès refusé ou ressource introuvable.")


def run(tool, ctx, arguments, db_path=None):
    try:
        conn = db.connect(db_path or db.DB_PATH)
    except Exception:
        return result("error", "Service indisponible.")
    actor = None
    target = "[invalide]"  # une saisie non validée n'est jamais recopiée dans l'audit
    try:
        conn.execute("BEGIN IMMEDIATE")
        params, invalid = None, []
        try:
            params = tool.params.model_validate(arguments)
        except ValidationError as exc:
            invalid = sorted({mask(str(e["loc"][0])) if e["loc"] else "arguments"
                              for e in exc.errors()})

        if not permissions.valid_context(conn, ctx):
            response = denied()
        else:
            actor = ctx["user_id"]
            if params is not None:
                target = tool.target(ctx, params)
            if not permissions.role_allows(ctx["role"], tool.name):
                response = denied()
            elif params is None:
                response = result("error", f"Arguments invalides : {', '.join(invalid)}.")
            else:
                response = tool.handler(conn, ctx, params)
                if response["data"] and "card_ref" in response["data"]:
                    target = response["data"]["card_ref"]

        audit.record(conn, actor, tool.name, target, response["status"])
        conn.commit()
        return response
    except Exception:
        conn.rollback()
        try:
            audit.record(conn, actor, tool.name, target, "error")
            conn.commit()
        except Exception:
            conn.rollback()
        return result("error", "L'opération a échoué.")
    finally:
        conn.close()
