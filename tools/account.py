from pydantic import Field

from security.masking import mask
from security.permissions import can_access_client
from tools.common import Params, Tool, denied, result, run


class BalanceParams(Params):
    account_ref: str = Field(pattern=r"^ACC-[0-9]{4}$", description="Référence, ex. ACC-1001")


def _handle(conn, ctx, p):
    row = conn.execute(
        "SELECT owner_id, rib, balance_cents FROM accounts WHERE ref = ?", (p.account_ref,)
    ).fetchone()
    if row is None or not can_access_client(conn, ctx, row["owner_id"]):
        return denied()
    return result("ok", "Solde consulté.", {
        "account_ref": p.account_ref,
        "rib": mask(row["rib"]),
        "balance_cents": row["balance_cents"],
        "currency": "MAD",
    })


TOOL = Tool("get_account_balance", "Consulte le solde d'un compte.",
            BalanceParams, _handle, lambda ctx, p: p.account_ref)


def get_account_balance(ctx, account_ref, *, db_path=None):
    return run(TOOL, ctx, {"account_ref": account_ref}, db_path)
