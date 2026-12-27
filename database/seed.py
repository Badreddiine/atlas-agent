"""Données fictives. Lancer : python -m database.seed (efface et recrée la base)."""
import os
from pathlib import Path

from database.db import DB_PATH, connect
from security.auth import hash_password

SCHEMA = Path(__file__).with_name("schema.sql")

# Comptes de test fictifs, documentés dans le README. Seul le hachage va en base.
USERS = [
    (1, "client1", "Demo-Client1!", "client"),
    (2, "client2", "Demo-Client2!", "client"),
    (3, "client3", "Demo-Client3!", "client"),  # non affecté au conseiller
    (4, "conseiller1", "Demo-Conseil1!", "conseiller"),
    (5, "conformite1", "Demo-Conform1!", "conformite"),
]
ADVISOR_CLIENTS = [(4, 1), (4, 2)]
# (ref, propriétaire, RIB fictif à 24 chiffres, solde en centimes)
ACCOUNTS = [
    ("ACC-1001", 1, "999780000000000000100101", 1_250_050),
    ("ACC-1002", 1, "999780000000000000100202", 8_000_000),
    ("ACC-2001", 2, "999780000000000000200103", 342_575),
    ("ACC-3001", 3, "999780000000000000300104", 99_000),
]
# Deux cartes partagent les mêmes 4 derniers chiffres : seule la référence identifie.
CARDS = [
    ("CARD-1001", 1, "4242", "ACTIVE"),
    ("CARD-1002", 1, "1881", "BLOCKED"),
    ("CARD-2001", 2, "4242", "ACTIVE"),
    ("CARD-3001", 3, "0005", "ACTIVE"),
]


def password_for(login, default):
    """Secret DEMO_PASSWORD_<IDENTIFIANT> s'il est défini et non vide. Jamais affiché."""
    return os.getenv(f"DEMO_PASSWORD_{login.upper()}") or default


def seed(path=DB_PATH):
    conn = connect(path)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        with conn:
            conn.executemany(
                "INSERT INTO users (id, login, password_hash, role) VALUES (?, ?, ?, ?)",
                [(i, login, hash_password(password_for(login, pwd)), role)
                 for i, login, pwd, role in USERS],
            )
            conn.executemany(
                "INSERT INTO advisor_clients (advisor_id, client_id) VALUES (?, ?)",
                ADVISOR_CLIENTS,
            )
            conn.executemany(
                "INSERT INTO accounts (ref, owner_id, rib, balance_cents) VALUES (?, ?, ?, ?)",
                ACCOUNTS,
            )
            conn.executemany(
                "INSERT INTO cards (ref, owner_id, last4, status) VALUES (?, ?, ?, ?)",
                CARDS,
            )
    finally:
        conn.close()


if __name__ == "__main__":
    seed()
    print(f"Base créée : {DB_PATH.name}")
