"""LoRA contre prompt seul, sur le même jeu de test.

    python -m evaluation.compare --estimate   # requêtes nécessaires, sans appel
    python -m evaluation.compare              # prompt (avec cache) puis comparaison

Chaque réponse est mise en cache : après un 429, relancer reprend où on s'était arrêté.
Les prédictions LoRA (entraînements Colab) viennent de evaluation/essais/*.json, un fichier par essai.
Relancer ne duplique rien : un run de mêmes nom et paramètres est mis à jour.
"""
import argparse
import hashlib
import json
import os
import time
from pathlib import Path

from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score

from classification.split import LABELS, dataset_hash, load, split
from llm import client

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "evaluation" / "cache" / "prompt_predictions.json"
LORA_RUNS = ROOT / "evaluation" / "essais"
MAX_WAIT_S = 120  # au-delà (quota journalier), on s'arrête et on relance plus tard
INVALID = "INVALIDE"


def parse_label(answer):
    word = answer.strip().strip(".*«»\"' ").upper().replace("É", "E")
    return word if word in LABELS else INVALID


def cache_key(model, system, text):
    return hashlib.sha256(json.dumps([model, system, client.TEMPERATURE, text]).encode()).hexdigest()


def read_cache(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_cache(path, cache):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)  # un arrêt brutal ne corrompt pas le cache


def classify_with_prompt(texts, model, *, llm=None, cache_path=CACHE, sleep=time.sleep):
    """{texte: {label, seconds}}. S'arrête (liste incomplète) si le quota est épuisé."""
    llm = llm or client.stream
    system = client.prompt("classification")
    cache, results = read_cache(cache_path), {}
    for text in texts:
        key = cache_key(model, system, text)
        while key not in cache:
            start = time.perf_counter()
            try:
                answer = "".join(v for kind, v in llm(
                    [{"role": "system", "content": system}, {"role": "user", "content": text}])
                    if kind == "text")
            except client.LLMError as exc:
                if exc.retry_after is None or exc.retry_after > MAX_WAIT_S:
                    print(f"Arrêt : {exc} ({len(results)}/{len(texts)} faits, cache conservé)")
                    return results
                sleep(exc.retry_after + 1)
                continue
            cache[key] = {"label": parse_label(answer), "raw": answer,
                          "seconds": round(time.perf_counter() - start, 2)}
            write_cache(cache_path, cache)
        results[text] = cache[key]
    return results


def metrics(truth, predicted):
    return {
        "f1_macro": f1_score(truth, predicted, labels=LABELS, average="macro", zero_division=0),
        "accuracy": accuracy_score(truth, predicted),
        "recall": dict(zip(LABELS, recall_score(truth, predicted, labels=LABELS, average=None,
                                                zero_division=0).tolist())),
        "confusion": confusion_matrix(truth, predicted, labels=LABELS + [INVALID]).tolist(),
        "invalid": sum(p == INVALID for p in predicted),
    }


def log_mlflow(name, params, scores, history=(), uri=None):
    import mlflow
    mlflow.set_tracking_uri(uri or f"sqlite:///{(ROOT / 'mlflow.db').as_posix()}")
    experiment = mlflow.set_experiment("classification")
    wanted = {k: str(v) for k, v in params.items()}
    same = [r for r in mlflow.search_runs([experiment.experiment_id], output_format="list")
            if r.info.run_name == name and r.data.params == wanted]
    with mlflow.start_run(run_id=same[0].info.run_id if same else None,
                          run_name=None if same else name):
        mlflow.log_params(params)
        mlflow.log_metrics({"f1_macro": scores["f1_macro"], "accuracy": scores["accuracy"],
                            "invalid": scores["invalid"],
                            **{f"recall_{k}": v for k, v in scores["recall"].items()}})
        mlflow.log_dict({"labels": LABELS + [INVALID], "matrix": scores["confusion"]},
                        "confusion.json")
        for epoch in history:
            mlflow.log_metrics({"loss": epoch["loss"], "val_f1_macro": epoch["val_f1_macro"]},
                               step=epoch["epoch"])


def lora_methods(texts, folder=LORA_RUNS):
    """{nom: (prédictions, paramètres, historique)} pour chaque essai enregistré."""
    methods = {}
    for path in sorted(folder.glob("*.json")):
        run = json.loads(path.read_text(encoding="utf-8"))
        if run["dataset_hash"] != dataset_hash() or set(run["predictions"]) != set(texts):
            raise SystemExit(f"{path.name} : essai fait sur un autre jeu, réentraîner.")
        methods[f"lora-{run['params']['epochs']}-epoques"] = (
            [run["predictions"][t] for t in texts], {"model": run["model"], **run["params"]},
            run["history"])
    return methods


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--estimate", action="store_true")
    args = parser.parse_args()
    client.load_dotenv(ROOT / ".env")
    model = os.getenv("GROQ_MODEL", "")
    test = split(load())["test"]
    texts, truth = [r["text"] for r in test], [r["label"] for r in test]
    if args.estimate:
        cache, system = read_cache(CACHE), client.prompt("classification")
        missing = sum(cache_key(model, system, t) not in cache for t in texts)
        print(f"modèle {model} : {len(texts)} exemples de test, {missing} requêtes à faire")
        return

    methods = {}
    answers = classify_with_prompt(texts, model)
    if len(answers) == len(texts):
        version = client.PROMPT_VERSIONS["classification"]
        name = f"prompt-{version}-{model.split('/')[-1]}"
        methods[name] = ([answers[t]["label"] for t in texts],
                         {"model": model, "prompt_version": version,
                          "temperature": client.TEMPERATURE}, ())
    methods.update(lora_methods(texts))

    for name, (predicted, params, history) in methods.items():
        scores = metrics(truth, predicted)
        log_mlflow(name, {**params, "dataset_hash": dataset_hash(), "n_test": len(texts)}, scores,
                   history)
        print(f"{name} : F1 macro {scores['f1_macro']:.3f} | exactitude {scores['accuracy']:.3f} "
              f"| invalides {scores['invalid']} | n={len(texts)}")
        print("  rappel :", {k: round(v, 2) for k, v in scores["recall"].items()})


if __name__ == "__main__":
    main()
