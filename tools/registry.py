"""Seule porte d'entrée de l'agent vers les outils. ctx n'est dans aucun schéma."""
from database import db
from security import audit, permissions
from tools import account, card, complaint, loan
from tools.common import denied, run

TOOLS = {m.TOOL.name: m.TOOL for m in (account, loan, card, complaint)}


def llm_schemas():
    """Schémas au format « function calling » (Groq)."""
    return [{"type": "function", "function": {
        "name": t.name, "description": t.description,
        "parameters": t.params.model_json_schema(),
    }} for t in TOOLS.values()]


def execute(ctx, name, arguments, *, db_path=None):
    """Exécute l'appel proposé par le LLM ; un outil inconnu est refusé et audité."""
    tool = TOOLS.get(name)
    if tool is None:
        conn = db.connect(db_path or db.DB_PATH)
        try:
            with conn:
                actor = ctx["user_id"] if permissions.valid_context(conn, ctx) else None
                audit.record(conn, actor, "outil_inconnu", "[invalide]", "denied")
        finally:
            conn.close()
        return denied()
    return run(tool, ctx, arguments, db_path)
