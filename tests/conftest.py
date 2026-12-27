import pytest

from classification import predict
from database.db import connect
from database.seed import seed


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    seed(path)
    return path


@pytest.fixture
def conn(db_path):
    connection = connect(db_path)
    yield connection
    connection.close()


@pytest.fixture(autouse=True)
def no_trained_model(monkeypatch, tmp_path):
    """Les tests ne dépendent pas du modèle présent (ou non) sur la machine."""
    monkeypatch.setattr(predict, "MODEL_DIR", tmp_path / "sans-modele")


@pytest.fixture(autouse=True)
def no_tracing_in_project(monkeypatch):
    """Les tests n'écrivent pas dans mlflow.db ; test_tracing l'active sur un dossier temporaire."""
    from agent import tracing
    monkeypatch.setattr(tracing, "ENABLED", False)
