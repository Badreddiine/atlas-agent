from decimal import ROUND_HALF_UP, Decimal

from pydantic import Field

from tools.common import Params, Tool, result, run


class LoanParams(Params):
    capital: Decimal = Field(gt=0, le=10_000_000, decimal_places=2, description="Capital en MAD")
    taux_annuel: Decimal = Field(ge=0, le=100, description="Taux nominal annuel en %")
    duree_mois: int = Field(ge=1, le=360, strict=True, description="Durée en mois")


def monthly_payment(capital, taux_annuel, duree_mois):
    """Mensualité exacte en Decimal, arrondie au centime à la fin."""
    i = taux_annuel / Decimal(1200)
    if i == 0:
        payment = capital / duree_mois
    else:
        payment = capital * i / (1 - (1 + i) ** -duree_mois)
    return payment.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _cents(amount):
    return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _handle(conn, ctx, p):
    payment = monthly_payment(p.capital, p.taux_annuel, p.duree_mois)
    total = payment * p.duree_mois
    return result("ok", "Simulation indicative.", {
        # La demande est rappelée : sans elle, le modèle ne reliait pas le résultat à la question.
        "capital_cents": _cents(p.capital),
        "taux_annuel_pourcent": str(p.taux_annuel),
        "duree_mois": p.duree_mois,
        "mensualite_cents": _cents(payment),
        "cout_interets_cents": _cents(total - p.capital),
        "total_cents": _cents(total),
        "currency": "MAD",
        "hypotheses": "Taux fixe, mensualités constantes, hors assurance et frais. "
                      "Coût calculé avec la mensualité arrondie.",
    })


TOOL = Tool("simulate_loan", "Simule un crédit à mensualités constantes.",
            LoanParams, _handle, lambda ctx, p: "simulation")


def simulate_loan(ctx, capital, taux_annuel, duree_mois, *, db_path=None):
    args = {"capital": capital, "taux_annuel": taux_annuel, "duree_mois": duree_mois}
    return run(TOOL, ctx, args, db_path)
