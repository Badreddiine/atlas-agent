"""classify(text) avec l'adaptateur entraîné sur Colab (models/lora/adapter).

La classe est une indication : elle ne donne ni ne retire aucun droit.
"""
import hashlib
from functools import lru_cache
from pathlib import Path

from classification.split import LABELS
from security.masking import mask

MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "lora"
BASE_MODEL = "distilbert-base-multilingual-cased"
MAX_LENGTH = 64  # comme à l'entraînement


class ModelUnavailable(Exception):
    pass


def available():
    return (MODEL_DIR / "adapter" / "adapter_model.safetensors").exists()


@lru_cache(maxsize=1)
def _load(directory):
    from peft import PeftModel
    from safetensors import safe_open
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    weights = directory / "adapter_model.safetensors"
    with safe_open(weights, framework="pt") as f:
        names = " ".join(f.keys())
    # Sans la tête entraînée, les prédictions seraient du hasard : mieux vaut refuser.
    for needed in ("lora_", ".pre_classifier.", ".classifier."):
        if needed not in names:
            raise ModelUnavailable(f"Adaptateur incomplet : {needed} absent.")
    base = AutoModelForSequenceClassification.from_pretrained(BASE_MODEL, num_labels=len(LABELS))
    model = PeftModel.from_pretrained(base, directory).eval()
    version = "lora-" + hashlib.sha256(weights.read_bytes()).hexdigest()[:8]
    return AutoTokenizer.from_pretrained(directory), model, version


def classify(text):
    """{label, model_version}. Le texte est masqué avant d'entrer dans le modèle."""
    import torch

    if not available():
        raise ModelUnavailable("Modèle absent : placer le résultat Colab dans models/lora/.")
    tokenizer, model, version = _load(MODEL_DIR / "adapter")
    batch = tokenizer(mask(text), truncation=True, max_length=MAX_LENGTH, return_tensors="pt")
    with torch.no_grad():
        best = model(**batch).logits.argmax(-1).item()
    return {"label": LABELS[best], "model_version": version}
