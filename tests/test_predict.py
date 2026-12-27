"""Script d'entraînement et predict.py sur un DistilBERT MINUSCULE et aléatoire.

On vérifie le code de bout en bout ; les scores obtenus ici n'ont aucun sens.
"""
import json
import zipfile

import pytest
import torch
import transformers
from transformers import (BertTokenizerFast, DistilBertConfig,
                          DistilBertForSequenceClassification)

from agent.loop import Turn, run_turn
from classification import predict, train_lora
from classification.make_colab import FILES, build
from classification.split import LABELS, dataset_hash
from security.auth import sign_in


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    """Exécute train_lora.main() en remplaçant le gros modèle par un minuscule."""
    folder = tmp_path_factory.mktemp("lora")
    vocab = folder / "vocab.txt"
    letters = "abcdefghijklmnopqrstuvwxyz"
    vocab.write_text("\n".join(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *letters,
                                *[f"##{c}" for c in letters]]), encoding="utf-8")

    def tiny_model(*args, **kwargs):
        torch.manual_seed(len(tiny_calls))  # tête différente à chaque chargement, comme en vrai
        tiny_calls.append(1)
        config = DistilBertConfig(vocab_size=60, dim=32, hidden_dim=64, n_layers=1, n_heads=2,
                                  num_labels=len(LABELS))
        torch.manual_seed(0)
        model = DistilBertForSequenceClassification(config)
        torch.manual_seed(len(tiny_calls))
        model.pre_classifier.reset_parameters()
        model.classifier.reset_parameters()
        return model

    tiny_calls = []
    patch = pytest.MonkeyPatch()
    patch.setattr(transformers.AutoModelForSequenceClassification, "from_pretrained", tiny_model)
    original = transformers.AutoTokenizer.from_pretrained
    patch.setattr(transformers.AutoTokenizer, "from_pretrained",
                  lambda name, **kw: original(name, **kw) if str(name).startswith(str(folder))
                  else BertTokenizerFast(vocab_file=str(vocab)))
    patch.setattr(train_lora, "OUT", folder / "lora_out")
    patch.setattr(train_lora, "EPOCHS", 1)
    train_lora.main()
    yield folder / "lora_out"
    patch.undo()


def test_training_script_produces_what_the_project_expects(trained):
    result = json.loads((trained / "test_predictions.json").read_text(encoding="utf-8"))
    assert result["dataset_hash"] == dataset_hash() and len(result["predictions"]) == 44
    assert (trained / "adapter" / "adapter_model.safetensors").exists()


def test_predict_reproduces_the_training_predictions(trained, monkeypatch):
    monkeypatch.setattr(predict, "MODEL_DIR", trained)
    predict._load.cache_clear()
    result = json.loads((trained / "test_predictions.json").read_text(encoding="utf-8"))
    for text, expected in result["predictions"].items():
        answer = predict.classify(text)
        assert answer["label"] == expected
        assert answer["model_version"].startswith("lora-")


def test_missing_model_is_reported():
    with pytest.raises(predict.ModelUnavailable):
        predict.classify("bonjour")


@pytest.mark.parametrize("with_model", [True, False])
def test_chat_works_with_or_without_the_model(trained, monkeypatch, db_path, with_model):
    if with_model:
        monkeypatch.setattr(predict, "MODEL_DIR", trained)
        predict._load.cache_clear()
    ctx = sign_in("client1", "Demo-Client1!", db_path)
    turn = Turn()
    text = "".join(run_turn(ctx, "Bonjour", [], turn, db_path=db_path,
                            llm=lambda m, t=None: iter([("text", "Bonjour.")])))
    assert text == "Bonjour." and bool(turn.intent) is with_model


def test_colab_package_is_complete(tmp_path):
    build(tmp_path)
    assert zipfile.ZipFile(tmp_path / "atlas_colab.zip").namelist() == FILES
    cells = json.loads((tmp_path / "train_atlas.ipynb").read_text(encoding="utf-8"))["cells"]
    assert len(cells) == 5 and any("train_lora.py" in c["source"] for c in cells)
