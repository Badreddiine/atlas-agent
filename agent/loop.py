"""Boucle de l'agent : 3 appels au LLM au maximum.

Phase 1 (outils) : le LLM voit la demande mais JAMAIS les documents.
Phase 2 (réponse) : le LLM voit les documents mais n'a AUCUN outil.
Un texte de document ne peut donc déclencher aucune action.
"""
import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

from agent import tracing
from classification.predict import classify
from llm import client
from rag.search import TOP_K, document_sections, search
from security.masking import mask, mask_data
from tools import registry
from tools.common import money
from tools.refs import accessible_refs

MAX_LLM_CALLS = 3
MAX_TOOLS_PER_CALL = 3
HISTORY_MESSAGES = 12


@dataclass
class Turn:
    question: str = ""            # message masqué, à conserver dans l'historique
    answer: str = ""
    llm_calls: int = 0
    tools: list = field(default_factory=list)    # (nom, résultat)
    sources: list = field(default_factory=list)  # extraits fournis au modèle
    confirmation: dict | None = None             # pour les boutons de l'interface
    error: str | None = None
    intent: dict | None = None      # {label, model_version}, indicatif
    accounts_asked: set = field(default_factory=set)  # références déjà passées à l'outil
    steps: list = field(default_factory=list)         # chronométrage, sans aucun contenu


@contextmanager
def _timed(turn, kind, name, **attributes):
    step = {"kind": kind, "name": name, "statut": "ok", "start": time.time_ns(), **attributes}
    try:
        yield step
    except BaseException:
        step["statut"] = "error"
        raise
    finally:
        step["end"] = time.time_ns()
        turn.steps.append(step)


def _execute(turn, ctx, name, arguments, db_path, origin="modele"):
    # Un nom inventé par le modèle peut contenir n'importe quoi : il n'entre pas dans la trace.
    label = name if name in registry.TOOLS else "outil_inconnu"
    with _timed(turn, "TOOL", label, origine=origin) as step:
        result = registry.execute(ctx, name, arguments, db_path=db_path)
        step["statut"] = result["status"]
    return result


def _for_llm(result):
    """Résultat d'outil envoyé au modèle : masqué, montants lisibles, sans identifiant de confirmation."""
    data = result["data"]
    if data:
        data = {k.removesuffix("_cents"): money(v) if k.endswith("_cents") else v
                for k, v in data.items() if k != "confirmation_id"}
    return json.dumps(mask_data({**result, "data": data}), ensure_ascii=False)


# « et son plafond ? » : reprend le sujet de la dernière question complète.
_FOLLOW_UP = re.compile(
    r"^(et|mais|aussi|pareil)\b|(?<![\w-])(son|sa|ses|leur|leurs|celui|celle|ceux|celles|"
    r"la même|le même)(?![\w-])", re.I)
MAX_FOLLOW_UP_WORDS = 10
MAX_EXTRACTS = TOP_K + 2


def _is_follow_up(text):
    return len(text.split()) <= MAX_FOLLOW_UP_WORDS and bool(_FOLLOW_UP.search(text))


def search_queries(question, history):
    """Formulations à chercher ; history et question sont déjà masqués.

    Question de suivi : la question seule (« et pour la Platinum ? » se suffit presque)
    ET la question précédée du dernier sujet (« et son plafond ? » ne se suffit pas).
    """
    if not _is_follow_up(question):
        return [question]  # nouveau sujet : l'ancien ne doit pas le faire passer
    for m in reversed(history):
        if m["role"] == "user" and not _is_follow_up(m["content"]):
            return [question, f"{m['content']} {question}"]
    return [question]


def retrieve(question, history, role):
    """Résultats de la question seule d'abord, complétés par ceux avec contexte, sans doublon.

    Question de suivi : on ne sait pas quelle section est visée (« et pour la Platinum ? »),
    donc la fiche la mieux classée est fournie en entier.
    """
    results = [search(query, role) for query in search_queries(question, history)]
    ordered = [s for found in results for s in found]
    if _is_follow_up(question) and ordered:
        best = ordered[0]
        ordered = document_sections(best["source"], role, best["score"]) + ordered
    merged = {}
    for s in ordered:
        merged.setdefault((s["source"], s["section"], s["text"]), s)
    return list(merged.values())[:MAX_EXTRACTS]


def _cited(answer, sources):
    """Liste exacte des sources citées par numéro, construite par le code."""
    numbers = sorted({int(n) for n in re.findall(r"[\[【](\d{1,2})[\]】]", answer)})
    lines = [f"- [{n}] {sources[n - 1]['source']}, {sources[n - 1]['section']}"
             for n in numbers if 1 <= n <= len(sources)]
    return "\n\nSources :\n" + "\n".join(lines) if lines else ""


_MARK = re.compile(r"\s*[\[【]\d{1,2}[\]】]")
_UNFINISHED_MARK = re.compile(r"\s*(?:[\[【]\d{0,2})?\Z")


def _without_citations(chunks):
    """Retire les [n] au fil du flux, même coupés entre deux morceaux."""
    pending = ""
    for chunk in chunks:
        pending = _MARK.sub("", pending + chunk)
        cut = _UNFINISHED_MARK.search(pending).start()
        if cut:
            yield pending[:cut]
        pending = pending[cut:]
    if pending:
        yield pending


def _call(llm, turn, messages, tools=None):
    if turn.llm_calls >= MAX_LLM_CALLS:
        raise client.LLMError("Demande trop complexe : précisez-la.")
    turn.llm_calls += 1
    return llm(messages, tools)


def _use_tools(llm, turn, ctx, history, refs, db_path):
    messages = [{"role": "system", "content": client.prompt("outils", references=refs)}]
    for m in history:
        # Une réponse tirée de documents n'entre pas dans la phase qui a des outils.
        content = "(réponse documentaire)" if m.get("from_docs") else m["content"]
        messages.append({"role": m["role"], "content": content})
    messages.append({"role": "user", "content": turn.question})

    while turn.llm_calls < MAX_LLM_CALLS - 1:  # un appel est réservé à la réponse
        calls = []
        with _timed(turn, "LLM", "llm_outils"):
            for kind, value in _call(llm, turn, messages, registry.llm_schemas()):
                if kind == "tool_calls":
                    calls = value[:MAX_TOOLS_PER_CALL]
        if not calls:
            return
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": c["id"], "type": "function",
             "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
            for c in calls]})
        for c in calls:
            try:
                arguments = json.loads(c["arguments"] or "{}")
            except ValueError:
                arguments = None
            if c["name"] == "get_account_balance" and isinstance(arguments, dict):
                turn.accounts_asked.add(str(arguments.get("account_ref", "")).strip().upper())
            result = _execute(turn, ctx, c["name"], arguments, db_path)
            turn.tools.append((c["name"], result))
            if result["status"] == "confirm":
                turn.confirmation = result["data"]
                return
            messages.append({"role": "tool", "tool_call_id": c["id"], "content": _for_llm(result)})


_ACCOUNT_REF = re.compile(r"(?<![\w-])ACC-[0-9]{4}(?![0-9])", re.I)


def _check_written_accounts(turn, ctx, db_path):
    """Un compte écrit par l'utilisateur passe toujours par l'outil, même si le modèle l'a omis.

    Seul le message de l'utilisateur est lu (jamais les documents), et seule une lecture est
    déclenchée : l'outil décide des droits et écrit l'audit.
    """
    written = dict.fromkeys(ref.upper() for ref in _ACCOUNT_REF.findall(turn.question))
    for ref in [r for r in written if r not in turn.accounts_asked][:MAX_TOOLS_PER_CALL]:
        result = _execute(turn, ctx, "get_account_balance", {"account_ref": ref}, db_path,
                          origin="filet")
        turn.tools.append(("get_account_balance", result))


def _summary(turn):
    return "\n".join(f"- {name} : {r['message']}"
                     + (f" ({r['data']['complaint_ref']})"
                        if r["data"] and "complaint_ref" in r["data"] else "")
                     for name, r in turn.tools)


def run_turn(ctx, message, history, turn, *, db_path=None, llm=None):
    """Générateur : produit la réponse par morceaux, remplit turn, puis trace le tour."""
    start, completed = time.time_ns(), False
    try:
        yield from _run(ctx, message, history, turn, db_path, llm)
        completed = True
    finally:
        tracing.record(turn, ctx.get("role"), start, time.time_ns(), completed)


def _run(ctx, message, history, turn, db_path, llm):
    llm = llm or client.stream
    turn.question = mask(message.strip())
    history = [{**m, "content": mask(m["content"])} for m in history[-HISTORY_MESSAGES:]]

    def say(text):
        turn.answer += text
        return text

    try:
        turn.intent = classify(turn.question)
    except Exception:  # modèle absent ou illisible : le chat fonctionne sans
        turn.intent = None

    try:
        refs = accessible_refs(ctx, db_path)
        _use_tools(llm, turn, ctx, history, refs, db_path)
        if not turn.confirmation:
            _check_written_accounts(turn, ctx, db_path)

        if turn.confirmation:  # la boucle s'arrête ici, sans autre appel au LLM
            card = turn.confirmation
            yield say(f"Demande de blocage enregistrée pour la carte {card['card_ref']} "
                      f"(finit par {card['last4']}). **La carte reste active** tant que vous "
                      "n'avez pas confirmé deux fois avec les boutons ci-dessous.")
            others = [t for t in turn.tools if t[1]["status"] != "confirm"]
            if others:
                yield say("\n\n" + _summary(Turn(tools=others)))
            return

        # Un refus est annoncé par le code, mot pour mot : le modèle ne le reformule pas.
        refused = [r["message"] for _, r in turn.tools if r["status"] == "denied"]
        if refused:
            yield say(refused[0])
            if len(refused) == len(turn.tools):
                return  # rien d'autre à rédiger : pas d'appel au LLM
            yield say("\n\n")

        with _timed(turn, "RETRIEVER", "recherche") as step:
            turn.sources = retrieve(turn.question, history, ctx["role"])
            step["extraits"] = len(turn.sources)
        extracts = "\n\n".join(f"[{n}] {s['source']}, {s['section']}\n{s['text']}"
                               for n, s in enumerate(turn.sources, 1)) or "Aucun extrait pertinent."
        results = "\n".join(f"{name} : {_for_llm(r)}" for name, r in turn.tools
                            if r["status"] != "denied") or "Aucun."
        messages = [{"role": "system", "content": client.prompt("reponse", role=ctx["role"])}]
        messages += [{"role": m["role"], "content": m["content"]} for m in history]
        messages.append({"role": "user", "content":
                         f"<references>\n{refs}\n</references>\n<extraits>\n{extracts}\n</extraits>\n"
                         f"<resultats>\n{results}\n</resultats>\n\nQuestion : {turn.question}"})
        # Réponse issue d'un outil, ou sans aucun extrait : aucune citation.
        citable = bool(turn.sources) and not turn.tools
        with _timed(turn, "LLM", "llm_reponse"):
            chunks = (value for kind, value in _call(llm, turn, messages) if kind == "text")
            for value in chunks if citable else _without_citations(chunks):
                yield say(value)
        if not turn.answer.strip():
            raise client.LLMError("Le modèle n'a pas produit de réponse. Reformulez.")
        cited = _cited(turn.answer, turn.sources) if citable else ""
        if cited:
            yield say(cited)
    except client.LLMError as exc:
        turn.error = str(exc)
        yield say(("\n\n" if turn.answer else "") + turn.error)
        if turn.tools:  # ne pas cacher une action déjà faite
            yield say("\n\nRésultat des opérations :\n" + _summary(turn))
