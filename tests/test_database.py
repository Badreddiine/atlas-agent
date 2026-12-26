import sqlite3

import pytest

from database.db import connect
from database.seed import USERS, seed


def count(conn, sql, params=()):
    return conn.execute(sql, params).fetchone()[0]


def test_seed_is_replayable(db_path):
    seed(db_path)
    conn = connect(db_path)
    assert count(conn, "SELECT COUNT(*) FROM users") == len(USERS)
    conn.close()


def test_at_least_three_clients_one_unassigned(conn):
    assert count(conn, "SELECT COUNT(*) FROM users WHERE role = ?", ("client",)) >= 3
    unassigned = count(
        conn,
        "SELECT COUNT(*) FROM users WHERE role = ? "
        "AND id NOT IN (SELECT client_id FROM advisor_clients)",
        ("client",),
    )
    assert unassigned >= 1


def test_no_plaintext_password_in_database(conn, db_path):
    raw = db_path.read_bytes()
    for _, _, password, _ in USERS:
        assert password.encode() not in raw
    hashes = [r[0] for r in conn.execute("SELECT password_hash FROM users")]
    assert all(h.startswith("scrypt$") for h in hashes)
    assert len(set(hashes)) == len(hashes)


def test_amounts_are_integer_cents(conn):
    types = [r[0] for r in conn.execute("SELECT typeof(balance_cents) FROM accounts")]
    assert types and set(types) == {"integer"}
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE accounts SET balance_cents = ? WHERE ref = ?", (10.5, "ACC-1001"))


def test_foreign_keys_enforced(conn):
    assert count(conn, "PRAGMA foreign_keys") == 1
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO cards (ref, owner_id, last4, status) VALUES (?, ?, ?, ?)",
            ("CARD-X", 999, "0000", "ACTIVE"),
        )


@pytest.mark.parametrize("advisor_id, client_id", [(1, 3), (4, 5), (4, 4)])
def test_assignment_requires_correct_roles(conn, advisor_id, client_id):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO advisor_clients (advisor_id, client_id) VALUES (?, ?)",
            (advisor_id, client_id),
        )
