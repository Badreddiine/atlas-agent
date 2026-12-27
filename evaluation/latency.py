"""Mesure où passe le temps. python -m evaluation.latency"""
import logging
import tempfile
import time
from pathlib import Path

import groq

from agent.loop import Turn, run_turn
from database.db import connect
from database.seed import seed
from llm import client
from rag.search import search
from security.auth import authenticate


class Trace(logging.Handler):
    """Codes HTTP et réessais du SDK (ni en-têtes ni clé)."""

    def emit(self, record):
        message = record.getMessage()
        if "HTTP/" in message or "Retrying" in message:
            print(f"    [{record.name}] {message.split('https://api.groq.com')[-1]}")


def timed_stream(messages, tools=None):
    start, first = time.perf_counter(), None
    for event in client.stream(messages, tools):
        first = first or time.perf_counter() - start
        yield event
    size = sum(len(str(m.get("content"))) for m in messages) + len(str(tools or ""))
    print(f"    appel {'outils' if tools else 'réponse'} : 1er morceau {first or 0:.2f} s, "
          f"total {time.perf_counter() - start:.2f} s, {size} caractères envoyés")


def show_limits():
    key, model = client._settings()
    raw = groq.Groq(api_key=key, max_retries=0).chat.completions.with_raw_response.create(
        model=model, messages=[{"role": "user", "content": "OK"}], max_completion_tokens=50)
    for name in ("limit-tokens", "remaining-tokens", "reset-tokens", "limit-requests"):
        print(f"  x-ratelimit-{name} : {raw.headers.get('x-ratelimit-' + name)}")


def main():
    for name in ("httpx", "groq._base_client"):
        logging.getLogger(name).setLevel(logging.INFO)
        logging.getLogger(name).addHandler(Trace())
    client.MAX_RETRIES = 6
    start = time.perf_counter()
    search("frais", "client")
    print(f"Chargement du modèle RAG + index : {time.perf_counter() - start:.2f} s")
    start = time.perf_counter()
    search("frais de la carte Gold", "client")
    print(f"Recherche suivante : {time.perf_counter() - start:.3f} s")
    print("Limites du compte :")
    show_limits()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "latence.db"
        seed(path)
        conn = connect(path)
        ctx = authenticate(conn, "client1", "Demo-Client1!")
        conn.close()
        for question in ["Quels sont les frais de la carte Gold ?"] * 6:
            print(f"- {question}")
            start = time.perf_counter()
            "".join(run_turn(ctx, question, [], Turn(), db_path=path, llm=timed_stream))
            print(f"    tour complet : {time.perf_counter() - start:.2f} s")


if __name__ == "__main__":
    main()
