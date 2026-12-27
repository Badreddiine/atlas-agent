"""Configuration par variables d'environnement et fichiers de déploiement."""
from database.db import connect
from database.seed import USERS, password_for, seed
from llm import client
from security.auth import authenticate

ROOT = client.ROOT


def test_demo_passwords_can_be_replaced_by_secrets(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DEMO_PASSWORD_CLIENT1", "Secret-Remplace-42!")
    monkeypatch.setenv("DEMO_PASSWORD_CLIENT2", "")  # secret vide : valeur de démonstration
    seed(tmp_path / "a.db")
    conn = connect(tmp_path / "a.db")
    default = USERS[0][2]
    assert authenticate(conn, "client1", "Secret-Remplace-42!")
    assert authenticate(conn, "client1", default) is None
    assert authenticate(conn, "client2", USERS[1][2])
    conn.close()
    assert password_for("client3", "x") == "x"
    assert "Secret-Remplace-42!" not in capsys.readouterr().out


def test_key_and_model_come_from_the_environment_without_env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "ROOT", tmp_path)  # pas de .env
    monkeypatch.setenv("GROQ_API_KEY", "cle-factice")
    monkeypatch.setenv("GROQ_MODEL", "modele-factice")
    assert client._settings() == ("cle-factice", "modele-factice")


def test_deployment_files():
    ignored = (ROOT / ".dockerignore").read_text(encoding="utf-8").split()
    assert {"**/.env", ".venv", "**/*.db"} <= set(ignored)
    assert "data" not in ignored
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert dockerfile.startswith("FROM python:3.12-slim") and "--server.port=7860" in dockerfile
