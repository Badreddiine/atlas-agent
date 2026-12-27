import hashlib
import hmac
import secrets

from database import db

_N, _R, _P = 2**14, 8, 1


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        algo, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=_N, r=_R, p=_P)
        return hmac.compare_digest(candidate, bytes.fromhex(digest))
    except ValueError:
        return False


# Vérifié quand l'identifiant n'existe pas, pour que la durée ne le révèle pas.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


def authenticate(conn, login, password):
    """Retourne le contexte de session {user_id, role, session_id}, ou None."""
    row = conn.execute(
        "SELECT id, password_hash, role FROM users WHERE login = ?", (login,)
    ).fetchone()
    valid = verify_password(password, row["password_hash"] if row else _DUMMY_HASH)
    if row is None or not valid:
        return None
    return {"user_id": row["id"], "role": row["role"], "session_id": secrets.token_urlsafe(24)}


def sign_in(login, password, db_path=None):
    """authenticate() avec sa propre connexion, pour l'interface."""
    conn = db.connect(db_path or db.DB_PATH)
    try:
        return authenticate(conn, login, password)
    finally:
        conn.close()
