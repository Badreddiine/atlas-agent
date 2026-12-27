FROM python:3.12-slim

ENV HF_HOME=/opt/hf \
    PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1

# Utilisateur non root : il écrit atlas.db et mlflow.db dans /app.
RUN useradd --create-home --uid 1000 user && mkdir -p /app /opt/hf && chown user:user /app /opt/hf
WORKDIR /app

# torch sans CUDA (aucun GPU nécessaire), puis le reste des dépendances.
RUN pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
RUN pip install -r requirements.txt

USER user

# Modèles de base inclus dans l'image : aucun téléchargement au démarrage.
RUN python -c "from sentence_transformers import SentenceTransformer as S; \
from transformers import AutoModelForSequenceClassification as M, AutoTokenizer as T; \
S('intfloat/multilingual-e5-small', device='cpu'); \
name = 'distilbert-base-multilingual-cased'; T.from_pretrained(name); M.from_pretrained(name)"
ENV HF_HUB_OFFLINE=1

COPY --chown=user:user . .

EXPOSE 7860
# La base de démonstration est recréée à chaque démarrage, avec les secrets du moment.
CMD ["sh", "-c", "python -m database.seed && exec streamlit run app.py --server.port=7860 --server.address=0.0.0.0 --server.headless=true"]
