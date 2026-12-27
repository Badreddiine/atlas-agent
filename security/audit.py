import uuid
from datetime import datetime, timezone

from security.masking import mask


def record(conn, actor_id, action, target, decision):
    """Ajoute une ligne d'audit, dans la transaction en cours."""
    conn.execute(
        "INSERT INTO audit_logs (actor_id, action, masked_target, decision, correlation_id, at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (actor_id, mask(action)[:64], mask(target)[:64], decision, uuid.uuid4().hex,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
