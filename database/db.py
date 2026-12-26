import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "atlas.db"


def connect(path=DB_PATH):
    """Ouvre la base avec les clés étrangères activées (réglage propre à chaque connexion)."""
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn
