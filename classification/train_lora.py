"""DistilBERT multilingue + LoRA (PEFT, SEQ_CLS) pour les 6 classes. À lancer sur Colab (GPU).

Envoyer dataset.csv, split.py et train_lora.py dans le même dossier, puis :
    !pip install -q "peft==0.22.0" "transformers==5.27.1"
    !python train_lora.py
Rapporter le dossier lora_out/ (zip) dans models/lora/ du projet.
"""
import json
import random
import time
from pathlib import Path

import torch
from peft import LoraConfig, TaskType, get_peft_model
from sklearn.metrics import f1_score
from transformers import AutoModelForSequenceClassification, AutoTokenizer

try:
    from classification.split import LABELS, SEED, dataset_hash, load, split
except ImportError:  # sur Colab, les fichiers sont côte à côte
    from split import LABELS, SEED, dataset_hash, load, split

BASE_MODEL = "distilbert-base-multilingual-cased"
OUT = Path("lora_out")
EPOCHS, BATCH, LEARNING_RATE, MAX_LENGTH = 30, 16, 5e-4, 64
LORA = dict(r=8, lora_alpha=16, lora_dropout=0.1, target_modules=["q_lin", "v_lin"])


def build_model(base):
    """Ajoute LoRA ; la tête de classification reste entraînée en entier."""
    return get_peft_model(base, LoraConfig(task_type=TaskType.SEQ_CLS, **LORA))


def predict(model, tokenizer, texts, device):
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), BATCH):
            batch = tokenizer(texts[i:i + BATCH], padding=True, truncation=True,
                              max_length=MAX_LENGTH, return_tensors="pt").to(device)
            out += [LABELS[k] for k in model(**batch).logits.argmax(-1).tolist()]
    return out


def main():
    torch.manual_seed(SEED)
    random.seed(SEED)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    parts = split(load())
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL)
    model = build_model(AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL, num_labels=len(LABELS),
        id2label=dict(enumerate(LABELS)), label2id={l: i for i, l in enumerate(LABELS)})).to(device)
    model.print_trainable_parameters()

    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),
                                  lr=LEARNING_RATE)
    train, validation = list(parts["train"]), parts["validation"]
    best, history, start = -1.0, [], time.time()
    for epoch in range(1, EPOCHS + 1):
        model.train()
        random.shuffle(train)
        losses = []
        for i in range(0, len(train), BATCH):
            rows = train[i:i + BATCH]
            batch = tokenizer([r["text"] for r in rows], padding=True, truncation=True,
                              max_length=MAX_LENGTH, return_tensors="pt").to(device)
            labels = torch.tensor([LABELS.index(r["label"]) for r in rows], device=device)
            loss = model(**batch, labels=labels).loss
            loss.backward()
            optimizer.step()
            optimizer.zero_grad()
            losses.append(loss.item())
        predicted = predict(model, tokenizer, [r["text"] for r in validation], device)
        score = f1_score([r["label"] for r in validation], predicted, labels=LABELS,
                         average="macro", zero_division=0)
        history.append({"epoch": epoch, "loss": sum(losses) / len(losses), "val_f1_macro": score})
        print(history[-1])
        if score > best:  # la meilleure époque est choisie sur la validation, jamais sur le test
            best = score
            model.save_pretrained(OUT / "adapter")
            tokenizer.save_pretrained(OUT / "adapter")

    # Recharge la meilleure époque, puis une seule évaluation sur le test.
    from peft import PeftModel
    base = AutoModelForSequenceClassification.from_pretrained(BASE_MODEL, num_labels=len(LABELS))
    model = PeftModel.from_pretrained(base, OUT / "adapter").to(device)
    texts = [r["text"] for r in parts["test"]]
    result = {
        "model": BASE_MODEL, "dataset_hash": dataset_hash(), "seed": SEED,
        "params": {**LORA, "epochs": EPOCHS, "batch": BATCH, "learning_rate": LEARNING_RATE},
        "device": device, "train_seconds": round(time.time() - start, 1), "history": history,
        "predictions": dict(zip(texts, predict(model, tokenizer, texts, device))),
    }
    (OUT / "test_predictions.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Test F1 macro :", f1_score([r["label"] for r in parts["test"]],
                                      list(result["predictions"].values()),
                                      labels=LABELS, average="macro", zero_division=0))


if __name__ == "__main__":
    main()
