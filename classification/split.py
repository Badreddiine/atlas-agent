"""Séparation 70/15/15 par paire de paraphrases. Sans dépendance : utilisé aussi sur Colab."""
import csv
import hashlib
import random
from pathlib import Path

LABELS = ["FRAUDE", "FRAIS", "CARTE", "CREDIT", "COMPTE", "AUTRE"]
DATASET = Path(__file__).with_name("dataset.csv")
SEED = 42


def load(path=DATASET):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    groups, texts = {}, set()
    for row in rows:
        key = row["text"].strip().lower()
        if row["label"] not in LABELS:
            raise ValueError(f"étiquette inconnue : {row['label']!r} ({row['text']})")
        if not key or key in texts:
            raise ValueError(f"texte vide ou en double : {row['text']!r}")
        texts.add(key)
        if groups.setdefault(row["group"], row["label"]) != row["label"]:
            raise ValueError(f"groupe {row['group']} : deux étiquettes différentes")
    return rows


def dataset_hash(path=DATASET):
    """Empreinte du contenu : garantit que les deux méthodes voient le même jeu."""
    content = "\n".join(f"{r['text']}|{r['label']}|{r['group']}" for r in load(path))
    return hashlib.sha256(content.encode()).hexdigest()[:12]


def split(rows, seed=SEED):
    """{'train', 'validation', 'test'} : un groupe entier va dans un seul jeu, par classe."""
    out = {"train": [], "validation": [], "test": []}
    rng = random.Random(seed)
    total = 0
    for label in LABELS:
        groups = sorted({r["group"] for r in rows if r["label"] == label})
        rng.shuffle(groups)
        # Arrondis cumulés : le total respecte 70/15/15 même si une classe ne tombe pas juste.
        before, total = total, total + len(groups)
        train = round(0.70 * total) - round(0.70 * before)
        validation = (round(0.85 * total) - round(0.70 * total)) - (
            round(0.85 * before) - round(0.70 * before))
        parts = {"train": groups[:train], "validation": groups[train:train + validation],
                 "test": groups[train + validation:]}
        for name, chosen in parts.items():
            out[name] += [r for r in rows if r["group"] in set(chosen)]
    return out
