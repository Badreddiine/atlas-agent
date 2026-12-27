"""Conversation de suivi avec le vrai modèle. python -m evaluation.live_followup"""
import tempfile
from pathlib import Path

from agent.loop import Turn, run_turn
from database.db import connect
from database.seed import seed
from llm import client
from security.auth import authenticate

QUESTIONS = ["Quels sont les frais de la carte Gold ?", "et son plafond ?",
             "Et pour la Platinum ?", "et la recette du couscous ?"]


def main():
    client.MAX_RETRIES = 6
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "suivi.db"
        seed(path)
        conn = connect(path)
        ctx = authenticate(conn, "client1", "Demo-Client1!")
        conn.close()
        history = []
        for question in QUESTIONS:
            turn = Turn()
            "".join(run_turn(ctx, question, history, turn, db_path=path))
            history += [{"role": "user", "content": turn.question},
                        {"role": "assistant", "content": turn.answer,
                         "from_docs": bool(turn.sources)}]
            print(f"\n=== {question}\n{turn.answer}")


if __name__ == "__main__":
    main()
