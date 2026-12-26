import pytest

from database.seed import USERS
from security.auth import authenticate, verify_password


@pytest.mark.parametrize("user_id, login, password, role", USERS)
def test_every_test_account_logs_in(conn, user_id, login, password, role):
    ctx = authenticate(conn, login, password)
    assert set(ctx) == {"user_id", "role", "session_id"}
    assert (ctx["user_id"], ctx["role"]) == (user_id, role)


def test_each_login_gets_a_new_session(conn):
    first = authenticate(conn, "client1", "Demo-Client1!")
    second = authenticate(conn, "client1", "Demo-Client1!")
    assert first["session_id"] != second["session_id"]


@pytest.mark.parametrize("login, password", [
    ("client1", "mauvais"),
    ("client1", ""),
    ("client1", "Demo-Client2!"),
    ("inconnu", "Demo-Client1!"),
    ("client1' OR '1'='1", "Demo-Client1!"),
])
def test_refused_logins(conn, login, password):
    assert authenticate(conn, login, password) is None


@pytest.mark.parametrize("stored", ["", "clair", "md5$aa$bb", "scrypt$zz$zz"])
def test_malformed_hash_is_refused(stored):
    assert verify_password("x", stored) is False
