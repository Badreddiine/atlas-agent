"""Module unique d'appel au LLM. Tout ce qui part vers Groq est masqué ici."""
import os
from pathlib import Path

import groq
from dotenv import load_dotenv

from security.masking import mask_data

ROOT = Path(__file__).resolve().parent.parent
PROMPT_VERSIONS = {"outils": "v2", "reponse": "v1", "classification": "v1"}  # actives
TEMPERATURE = 0.1
MAX_TOKENS = 1200
TIMEOUT_S = 30
MAX_RETRIES = 3  # quota de 8 000 jetons/min : le SDK attend le délai indiqué par Groq


class LLMError(Exception):
    """Message affichable à l'utilisateur, sans détail technique ni secret."""

    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after  # secondes, pour un quota dépassé


def prompt(name, **values):
    path = ROOT / "llm" / "prompts" / PROMPT_VERSIONS[name] / f"{name}.txt"
    return path.read_text(encoding="utf-8").format(**values)


def _settings():
    load_dotenv(ROOT / ".env")
    key, model = os.getenv("GROQ_API_KEY"), os.getenv("GROQ_MODEL")
    if not key or not model:
        raise LLMError("Configuration incomplète : GROQ_API_KEY et GROQ_MODEL dans .env.")
    return key, model


def _retry_after(exc):
    if not isinstance(exc, groq.RateLimitError):
        return None
    try:
        return float(exc.response.headers["retry-after"])
    except (KeyError, ValueError):
        return 60.0


def _explain(exc):
    if isinstance(exc, (groq.AuthenticationError, groq.PermissionDeniedError)):
        return "Clé Groq refusée. Vérifiez GROQ_API_KEY dans .env."
    if isinstance(exc, groq.NotFoundError):
        return "Modèle introuvable. Vérifiez GROQ_MODEL dans .env."
    if isinstance(exc, groq.RateLimitError):
        try:
            minutes = -(-int(float(exc.response.headers["retry-after"])) // 60)
        except (KeyError, ValueError):
            minutes = 1
        return f"Quota Groq atteint. Réessayez dans environ {max(minutes, 1)} min."
    if isinstance(exc, groq.APITimeoutError):  # avant APIConnectionError, sa classe mère
        return "Le modèle n'a pas répondu à temps. Réessayez."
    if isinstance(exc, groq.APIConnectionError):
        return "Connexion à Groq impossible. Vérifiez le réseau."
    return "Le service du modèle a renvoyé une erreur. Reformulez ou réessayez."


def stream(messages, tools=None):
    """Produit ("text", morceau) au fil de l'eau, puis ("tool_calls", liste) s'il y en a."""
    key, model = _settings()
    options = {"model": model, "messages": mask_data(messages), "temperature": TEMPERATURE,
               "max_completion_tokens": MAX_TOKENS, "stream": True}
    if tools:
        options["tools"] = tools
    if model.startswith("openai/gpt-oss"):
        options["reasoning_effort"] = "low"
    calls = {}
    try:
        client = groq.Groq(api_key=key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)
        for chunk in client.chat.completions.create(**options):
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                yield "text", delta.content
            for part in delta.tool_calls or []:
                call = calls.setdefault(part.index, {"id": "", "name": "", "arguments": ""})
                call["id"] = part.id or call["id"]
                if part.function:
                    call["name"] += part.function.name or ""
                    call["arguments"] += part.function.arguments or ""
    except groq.GroqError as exc:
        raise LLMError(_explain(exc), _retry_after(exc)) from None
    if calls:
        yield "tool_calls", [calls[i] for i in sorted(calls)]
