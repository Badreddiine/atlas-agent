"""Découpage des documents et construction d'un index FAISS par périmètre."""
import re
from functools import lru_cache
from pathlib import Path

import faiss

DOCS_DIR = Path(__file__).resolve().parent.parent / "data" / "docs"
MODEL_NAME = "intfloat/multilingual-e5-small"
SCOPES = ("public", "conseiller", "conformite")
CHUNK_WORDS, OVERLAP_WORDS = 200, 35  # environ 300 et 50 tokens en français
_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.S)


def parse(path):
    text = path.read_text(encoding="utf-8")
    header = _FRONT_MATTER.match(text)
    if not header:
        raise ValueError(f"{path.name} : en-tête manquant")
    meta = dict(line.split(": ", 1) for line in header.group(1).splitlines())
    if meta.get("scope") not in SCOPES:
        raise ValueError(f"{path.name} : périmètre invalide")
    sections = []
    for block in re.split(r"^## ", text[header.end():], flags=re.M)[1:]:
        title, _, body = block.partition("\n")
        sections.append((title.strip(), body.strip()))
    return meta, sections


def chunks(docs_dir=DOCS_DIR):
    out = []
    for path in sorted(docs_dir.glob("*.md")):
        meta, sections = parse(path)
        for section, body in sections:
            words = body.split()
            if len(words) <= CHUNK_WORDS:
                pieces = [body]  # garde la mise en forme (tableaux)
            else:
                step = CHUNK_WORDS - OVERLAP_WORDS
                pieces = [" ".join(words[i:i + CHUNK_WORDS])
                          for i in range(0, len(words) - OVERLAP_WORDS, step)]
            for piece in pieces:
                out.append({"text": piece, "section": section, "scope": meta["scope"],
                            "title": meta["title"],
                            "source": f"{meta['title']} (v{meta['version']})"})
    return out


@lru_cache(maxsize=1)
def model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME, device="cpu")


def embed(texts, prefix):
    return model().encode([prefix + t for t in texts], normalize_embeddings=True)


@lru_cache(maxsize=1)
def indexes():
    """{périmètre: (index FAISS, passages)}, construit une fois par processus."""
    everything = chunks()
    built = {}
    for scope in SCOPES:
        part = [c for c in everything if c["scope"] == scope]
        vectors = embed([f"{c['title']} - {c['section']}\n{c['text']}" for c in part], "passage: ")
        index = faiss.IndexFlatIP(vectors.shape[1])  # produit scalaire = cosinus
        index.add(vectors)
        built[scope] = (index, part)
    return built
