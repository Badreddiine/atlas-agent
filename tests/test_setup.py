import importlib
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ["ui", "agent", "llm", "rag", "tools", "security", "database",
            "classification", "evaluation"]
DEPENDENCIES = ["faiss", "groq", "mlflow", "peft", "pydantic", "dotenv",
                "sklearn", "sentence_transformers", "streamlit", "torch",
                "transformers"]


def test_python_312():
    assert sys.version_info[:2] == (3, 12)


@pytest.mark.parametrize("name", PACKAGES + DEPENDENCIES)
def test_import(name):
    importlib.import_module(name)


def test_env_is_ignored_by_git():
    result = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=ROOT)
    assert result.returncode == 0


def test_env_example_has_no_values():
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            assert line.endswith("="), line.split("=")[0]
