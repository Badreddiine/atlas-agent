"""Construit ce qu'il faut envoyer sur Colab. python -m classification.make_colab"""
import json
import zipfile
from pathlib import Path

from classification.split import dataset_hash, load

HERE = Path(__file__).resolve().parent
OUT = HERE / "colab"
FILES = ["dataset.csv", "split.py", "train_lora.py"]
CELLS = [
    "# 1. Vérifier le GPU (sinon : Exécution > Modifier le type d'exécution > GPU T4)\n!nvidia-smi",
    "# 2. Choisir atlas_colab.zip\nfrom google.colab import files\nfiles.upload()\n!unzip -o atlas_colab.zip",
    "# 3. Versions utilisées par le projet\n!pip install -q \"peft==0.22.0\" \"transformers==5.27.1\"",
    "# 4. Entraîner\n!python train_lora.py",
    "# 5. Rapporter le résultat\n!zip -r lora_out.zip lora_out\nfrom google.colab import files\nfiles.download(\"lora_out.zip\")",
]


def build(out=OUT):
    load()  # refuse un jeu de données invalide
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(out / "atlas_colab.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(HERE / name, name)
    notebook = {"nbformat": 4, "nbformat_minor": 5,
                "metadata": {"accelerator": "GPU",
                             "kernelspec": {"name": "python3", "display_name": "Python 3"}},
                "cells": [{"cell_type": "code", "id": f"cell{n}", "metadata": {}, "outputs": [],
                           "execution_count": None, "source": source}
                          for n, source in enumerate(CELLS, 1)]}
    (out / "train_atlas.ipynb").write_text(json.dumps(notebook, ensure_ascii=False, indent=1),
                                           encoding="utf-8")
    return out


if __name__ == "__main__":
    print(f"{build()} prêt (jeu de données {dataset_hash()})")
