import csv
from collections import Counter
from pathlib import Path

from security.masking import mask

PATH = Path(__file__).resolve().parent.parent / "classification" / "dataset.csv"
LABELS = {"FRAUDE", "FRAIS", "CARTE", "CREDIT", "COMPTE", "AUTRE"}


def rows():
    with PATH.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def test_300_examples_balanced():
    data = rows()
    assert len(data) == 300
    assert Counter(r["label"] for r in data) == {label: 50 for label in LABELS}


def test_texts_are_unique_and_not_empty():
    texts = [r["text"].strip().lower() for r in rows()]
    assert all(texts) and len(set(texts)) == len(texts)


def test_a_group_has_a_single_label():
    groups = {}
    for r in rows():
        groups.setdefault(r["group"], []).append(r["label"])
    assert all(len(labels) == 2 and len(set(labels)) == 1 for labels in groups.values())


def test_no_sensitive_number():
    assert all(mask(r["text"]) == r["text"] for r in rows())
