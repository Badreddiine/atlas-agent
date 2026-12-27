"""Une trace MLflow par tour d'agent (expérience « agent »).

Liste blanche : seules des métadonnées sont écrites. Aucun texte de question, de réponse ou de
document, aucun argument d'outil, aucune référence, aucun identifiant d'utilisateur ou de session.
"""
import logging
import os
from pathlib import Path

from llm import client
from rag.search import ROLE_SCOPES, THRESHOLD, TOP_K

ROOT = Path(__file__).resolve().parent.parent
ENABLED = True
TRACKING_URI = f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}"
EXPERIMENT = "agent"


def turn_status(turn, completed):
    if turn.error:
        return "error"
    if not completed:
        return "interrompu"
    if turn.confirmation:
        return "confirm"
    return "denied" if any(r["status"] == "denied" for _, r in turn.tools) else "ok"


def record(turn, role, start_ns, end_ns, completed):
    """Écrit la trace après le tour. Une panne de suivi ne doit jamais casser le chat."""
    if not ENABLED:
        return
    try:
        import mlflow

        mlflow.set_tracking_uri(TRACKING_URI)
        experiment = mlflow.set_experiment(EXPERIMENT).experiment_id
        status = turn_status(turn, completed)
        attributes = {
            "role": role if role in ROLE_SCOPES else "inconnu",
            "statut": status,
            "latence_s": round((end_ns - start_ns) / 1e9, 3),
            "modele": os.getenv("GROQ_MODEL", ""),
            "temperature": client.TEMPERATURE,
            "max_tokens": client.MAX_TOKENS,
            "top_k": TOP_K,
            "seuil": THRESHOLD,
            **{f"prompt_{k}": v for k, v in client.PROMPT_VERSIONS.items()},
            "appels_llm": turn.llm_calls,
            "outils": [s["name"] for s in turn.steps if s["kind"] == "TOOL"],
            "extraits": len(turn.sources),
            "classe": (turn.intent or {}).get("label"),
            "version_classificateur": (turn.intent or {}).get("model_version"),
        }
        root = mlflow.start_span_no_context("tour_agent", span_type="AGENT", attributes=attributes,
                                            experiment_id=experiment, start_time_ns=start_ns)
        for step in turn.steps:
            span = mlflow.start_span_no_context(
                step["name"], span_type=step["kind"], parent_span=root,
                start_time_ns=step["start"],
                attributes={k: v for k, v in step.items()
                            if k not in ("name", "kind", "start", "end")})
            span.end(end_time_ns=step["end"],
                     status="ERROR" if step["statut"] == "error" else "OK")
        root.end(end_time_ns=end_ns, status="ERROR" if status == "error" else "OK")
    except Exception as exc:
        logging.getLogger(__name__).warning("Trace MLflow non écrite (%s)", type(exc).__name__)
