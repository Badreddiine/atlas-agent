import pytest
from transformers import DistilBertConfig, DistilBertForSequenceClassification

from classification.split import LABELS, dataset_hash, load, split
from classification.train_lora import build_model
from evaluation.compare import (classify_with_prompt, log_mlflow, lora_methods, metrics,
                                parse_label)
from llm import client


@pytest.fixture(scope="module")
def parts():
    return split(load())


def test_split_is_70_15_15(parts):
    sizes = {k: len(v) for k, v in parts.items()}
    assert sizes == {"train": 210, "validation": 46, "test": 44}


def test_no_leak_between_sets(parts):
    for key in ("group", "text"):
        sets = [{r[key].strip().lower() for r in part} for part in parts.values()]
        assert not (sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])
    assert sum(map(len, parts.values())) == 300


def test_every_class_is_in_every_set(parts):
    for part in parts.values():
        assert {r["label"] for r in part} == set(LABELS)


def test_split_is_reproducible(parts):
    assert split(load()) == parts and len(dataset_hash()) == 12


@pytest.mark.parametrize("content", [
    "a;FRAIS;g1\na;FRAIS;g1", "a;INCONNU;g1", "a;FRAIS;g1\nb;CARTE;g1", " ;FRAIS;g1",
])
def test_bad_dataset_is_rejected(tmp_path, content):
    path = tmp_path / "d.csv"
    path.write_text("text;label;group\n" + content, encoding="utf-8")
    with pytest.raises(ValueError):
        load(path)


def test_lora_wraps_distilbert_without_training():
    """Architecture seule, sur un DistilBERT minuscule aléatoire (aucun téléchargement)."""
    config = DistilBertConfig(vocab_size=100, dim=32, hidden_dim=64, n_layers=1, n_heads=2,
                              num_labels=len(LABELS))
    model = build_model(DistilBertForSequenceClassification(config))
    trainable = [n for n, p in model.named_parameters() if p.requires_grad]
    assert any("q_lin" in n and "lora_" in n for n in trainable)
    assert any("v_lin" in n and "lora_" in n for n in trainable)
    assert any("classifier" in n for n in trainable)
    assert all("lora_" in n or "classifier" in n for n in trainable)


@pytest.mark.parametrize("answer, label", [
    ("FRAIS", "FRAIS"), (" crédit. ", "CREDIT"), ("**Carte**", "CARTE"),
    ("La classe est FRAIS", "INVALIDE"), ("", "INVALIDE"),
])
def test_parse_label(answer, label):
    assert parse_label(answer) == label


class Quota:
    """Répond, sauf aux appels listés dans failures (numéro -> retry_after)."""

    def __init__(self, failures=()):
        self.calls, self.failures = 0, dict(failures)

    def __call__(self, messages, tools=None):
        self.calls += 1
        if self.calls in self.failures:
            raise client.LLMError("Quota", self.failures[self.calls])
        yield "text", "FRAIS"


def run(llm, path, waits):
    return classify_with_prompt(["a", "b", "c"], "m", llm=llm, cache_path=path, sleep=waits.append)


def test_answers_are_cached(tmp_path):
    path, llm = tmp_path / "c.json", Quota()
    run(llm, path, [])
    assert run(llm, path, []).keys() == {"a", "b", "c"} and llm.calls == 3


def test_short_429_waits_and_continues(tmp_path):
    waits, llm = [], Quota({2: 6})
    assert len(run(llm, tmp_path / "c.json", waits)) == 3
    assert waits == [7] and llm.calls == 4


def test_daily_quota_stops_and_resumes(tmp_path):
    path, waits = tmp_path / "c.json", []
    assert list(run(Quota({2: 864}), path, waits)) == ["a"] and waits == []
    resumed = Quota()
    assert len(run(resumed, path, waits)) == 3 and resumed.calls == 2


def test_metrics_count_invalid_answers():
    scores = metrics(["FRAIS", "CARTE"], ["FRAIS", "INVALIDE"])
    assert scores["invalid"] == 1 and scores["accuracy"] == 0.5


def test_both_lora_runs_are_kept(parts):
    methods = lora_methods([r["text"] for r in parts["test"]])
    assert set(methods) == {"lora-5-epoques", "lora-30-epoques"}
    assert [len(history) for _, _, history in methods.values()] == [5, 30]


def test_mlflow_is_not_duplicated(tmp_path, monkeypatch):
    import mlflow
    monkeypatch.chdir(tmp_path)  # les artefacts vont dans tmp_path/mlruns
    previous, uri = mlflow.get_tracking_uri(), f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    scores = metrics(["FRAIS", "CARTE"], ["FRAIS", "CARTE"])
    try:
        for _ in range(2):
            log_mlflow("a", {"epochs": 5}, scores, [{"epoch": 1, "loss": 1.0, "val_f1_macro": 0.1}], uri)
        log_mlflow("a", {"epochs": 30}, scores, uri=uri)
        assert len(mlflow.search_runs(search_all_experiments=True)) == 2
    finally:
        mlflow.set_tracking_uri(previous)
