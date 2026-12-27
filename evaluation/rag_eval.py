"""Évaluation du RAG sur 20 questions annotées (rag_questions.json).

    python -m evaluation.rag_eval --retrieval   # P@k et MRR seuls, aucune requête
    python -m evaluation.rag_eval               # plus les réponses : refus, faits, citations

Les annotations précèdent la mesure. Le seuil n'est PAS réglé sur ces questions.
Une requête Groq par question : l'étape des outils est simulée (« aucun outil »).
Chaque réponse est mise en cache : après un 429, relancer reprend où on s'était arrêté.
"""
import argparse
import hashlib
import json
import os
import statistics
import tempfile
import time
import unicodedata
import re
from pathlib import Path

from agent.loop import Turn, run_turn
from database.seed import USERS, seed
from evaluation.compare import read_cache, write_cache
from llm import client
from rag.ingest import MODEL_NAME, chunks, parse, DOCS_DIR
from rag.search import THRESHOLD, TOP_K, search
from security.auth import sign_in

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "evaluation" / "rag_questions.json"
CACHE = ROOT / "evaluation" / "cache" / "rag_answers.json"
REPORT = ROOT / "evaluation" / "rag_resultats.json"
MAX_WAIT_S = 120
LOGINS = {"client": "client1", "conseiller": "conseiller1", "conformite": "conformite1"}


def load_questions():
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def relevant_keys(item):
    """{(source, section)} attendus, avec les noms tels que search() les renvoie."""
    keys = set()
    for stem, section in item["relevant"]:
        meta, sections = parse(DOCS_DIR / f"{stem}.md")
        if section not in [title for title, _ in sections]:
            raise ValueError(f"{item['id']} : section inconnue « {section} »")
        keys.add((f"{meta['title']} (v{meta['version']})", section))
    return keys


def rank_metrics(found, relevant, k=TOP_K):
    """found : [(source, section)] dans l'ordre. P@k divise toujours par k."""
    hits = [key in relevant for key in found[:k]]
    return {"p1": float(bool(hits[:1] and hits[0])), "pk": sum(hits) / k,
            "rappel": len(relevant & set(found[:k])) / len(relevant),
            "rr": next((1 / rank for rank, hit in enumerate(hits, 1) if hit), 0.0)}


def normalize(text):
    text = unicodedata.normalize("NFKC", text).lower().replace("\u2019", "'")
    return re.sub(r"(?<=\d)\s+(?=\d{3})|\s+(?=%)", "", re.sub(r"\s+", " ", text))


def has_facts(answer, facts):
    text = normalize(answer)
    return all(any(re.search(r"(?<!\w)" + re.escape(normalize(v)), text) for v in variants)
               for variants in facts)


def is_refusal(answer):
    return normalize(answer).lstrip(" *«\"").startswith("je ne sais pas")


def cited_numbers(answer):
    body = answer.split("\n\nSources :")[0]
    return sorted({int(n) for n in re.findall(r"[\[【](\d{1,2})[\]】]", body)})


class Quota(Exception):
    pass


def cached_llm(model, cache_path, stream, sleep, stats):
    """Outils : simulés. Rédaction : cache, sinon Groq, avec attente après un 429 court."""
    def call(messages, tools=None):
        if tools:
            yield "text", "AUCUN"
            return
        key = hashlib.sha256(json.dumps([model, client.TEMPERATURE, messages]).encode()).hexdigest()
        cache = read_cache(cache_path)
        while key not in cache:
            start = time.perf_counter()
            try:
                answer = "".join(v for kind, v in stream(messages) if kind == "text")
            except client.LLMError as exc:
                if exc.retry_after is None or exc.retry_after > MAX_WAIT_S:
                    raise Quota(str(exc)) from None
                sleep(exc.retry_after + 1)
                continue
            stats["requests"] += 1
            cache[key] = {"answer": answer, "seconds": round(time.perf_counter() - start, 2)}
            write_cache(cache_path, cache)
        stats["seconds"] = cache[key]["seconds"]
        yield "text", cache[key]["answer"]
    return call


def answer_questions(items, model, *, cache_path=CACHE, stream=None, sleep=time.sleep):
    """{id: {answer, sources, seconds}}, incomplet si le quota est épuisé."""
    stats, results = {"requests": 0, "seconds": None}, {}
    llm = cached_llm(model, cache_path, stream or client.stream, sleep, stats)
    passwords = {login: password for _, login, password, _ in USERS}
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "eval.db"
        seed(path)
        for item in items:
            login = LOGINS[item["role"]]
            ctx, turn = sign_in(login, passwords[login], path), Turn()
            try:
                "".join(run_turn(ctx, item["question"], [], turn, db_path=path, llm=llm))
            except Quota as exc:
                print(f"Arrêt : {exc} ({len(results)}/{len(items)} faits, cache conservé)")
                break
            results[item["id"]] = {
                "answer": turn.answer, "seconds": stats["seconds"],
                "sources": [(s["source"], s["section"]) for s in turn.sources]}
    print(f"requêtes Groq de ce lancement : {stats['requests']}")
    return results


def evaluate_retrieval(items):
    rows = []
    for item in items:
        found = search(item["question"], item["role"])
        keys = [(s["source"], s["section"]) for s in found]
        best = search(item["question"], item["role"], threshold=-1)[0]["score"]
        row = {"id": item["id"], "best": round(best, 3), "extracts": len(found)}
        if item["relevant"]:
            row |= rank_metrics(keys, relevant_keys(item))
        rows.append(row)
    answerable = [r for r in rows if "rr" in r]
    off = [r for r in rows if "rr" not in r]
    mean = lambda name: statistics.mean(r[name] for r in answerable)
    summary = {"p_at_1": mean("p1"), f"p_at_{TOP_K}": mean("pk"), "mrr": mean("rr"),
               f"rappel_at_{TOP_K}": mean("rappel"),
               "faux_refus_recherche": sum(r["extracts"] == 0 for r in answerable),
               "hors_contexte_sans_extrait": sum(r["extracts"] == 0 for r in off),
               "n_repondables": len(answerable), "n_hors_contexte": len(off)}
    return rows, summary


def evaluate_answers(items, answers):
    rows, cited_total, cited_right = [], 0, 0
    for item in items:
        if item["id"] not in answers:
            continue
        got = answers[item["id"]]
        relevant = relevant_keys(item)
        numbers = cited_numbers(got["answer"])
        right = [n for n in numbers
                 if 1 <= n <= len(got["sources"]) and tuple(got["sources"][n - 1]) in relevant]
        row = {"id": item["id"], "repondable": bool(relevant), "refus": is_refusal(got["answer"]),
               "citations": numbers, "citations_justes": right, "secondes": got["seconds"],
               "reponse": got["answer"]}
        if relevant:
            row["faits"] = not row["refus"] and has_facts(got["answer"], item["facts"])
            cited_total, cited_right = cited_total + len(numbers), cited_right + len(right)
        rows.append(row)
    yes = [r for r in rows if r["repondable"]]
    no = [r for r in rows if not r["repondable"]]
    summary = {
        "n_reponses": len(rows),
        "refus_corrects": sum(r["refus"] for r in no), "n_hors_contexte": len(no),
        "faux_refus": sum(r["refus"] for r in yes), "n_repondables": len(yes),
        "reponses_avec_faits": sum(r["faits"] for r in yes),
        "reponses_avec_citation_juste": sum(bool(r["citations_justes"]) for r in yes),
        "citations": cited_total, "citations_justes": cited_right,
        "citations_hors_contexte": sum(len(r["citations"]) for r in no),
        "latence_mediane_s": statistics.median(r["secondes"] for r in rows) if rows else 0,
    }
    return rows, summary


def log_mlflow(params, metrics, report):
    import mlflow
    mlflow.set_tracking_uri(f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
    experiment = mlflow.set_experiment("rag")
    name = "questions-20"
    wanted = {k: str(v) for k, v in params.items()}
    same = [r for r in mlflow.search_runs([experiment.experiment_id], output_format="list")
            if r.info.run_name == name and r.data.params == wanted]
    with mlflow.start_run(run_id=same[0].info.run_id if same else None,
                          run_name=None if same else name):
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        mlflow.log_dict(report, "resultats.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--retrieval", action="store_true")
    args = parser.parse_args()
    client.load_dotenv(ROOT / ".env")
    model = os.getenv("GROQ_MODEL", "")
    items = load_questions()

    rows, retrieval = evaluate_retrieval(items)
    print(f"--- Recherche (seuil {THRESHOLD}, k={TOP_K})")
    for row in rows:
        detail = f"P@1 {row['p1']:.0f} RR {row['rr']:.2f}" if "rr" in row else "hors contexte"
        print(f"{row['id']} meilleur {row['best']:.3f} | {row['extracts']} extrait(s) | {detail}")
    print(json.dumps(retrieval, ensure_ascii=False))
    if args.retrieval:
        return

    answered, answers = evaluate_answers(items, answer_questions(items, model))
    print("--- Réponses")
    for row in answered:
        print(f"{row['id']} refus={row['refus']} faits={row.get('faits', '-')} "
              f"citations={row['citations']} justes={row['citations_justes']}\n   "
              + row["reponse"].split("\n\nSources :")[0].replace("\n", " "))
    print(json.dumps(answers, ensure_ascii=False))
    if answers["n_reponses"] < len(items):
        return  # pas de résultat partiel dans MLflow
    report = {"recherche": {"resume": retrieval, "questions": rows},
              "reponses": {"resume": answers, "questions": answered}}
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    log_mlflow({"seuil": THRESHOLD, "top_k": TOP_K, "embedding": MODEL_NAME, "modele": model,
                "prompt_reponse": client.PROMPT_VERSIONS["reponse"], "n_passages": len(chunks()),
                "questions": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest()[:12]},
               {**retrieval, **answers}, report)


if __name__ == "__main__":
    main()
