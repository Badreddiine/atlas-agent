import streamlit as st

from tools.common import money
from tools.loan import simulate_loan
from ui.common import header


def simulator():
    header("Simulateur de crédit", "Simulation indicative : elle n'engage pas la banque.")
    with st.form("loan"):
        capital, rate, months = st.columns(3)
        amount = capital.number_input("Capital (MAD)", 1_000, 10_000_000, 100_000, 1_000)
        annual = rate.number_input("Taux annuel (%)", 0.0, 100.0, 5.0, 0.1, format="%.2f")
        duration = months.number_input("Durée (mois)", 1, 360, 60, 1)
        submitted = st.form_submit_button("Simuler", type="primary")
    if not submitted:
        return
    response = simulate_loan(st.session_state.ctx, str(amount), f"{annual:.2f}", int(duration))
    if response["status"] != "ok":
        st.error(response["message"])
        return
    data = response["data"]
    monthly, interest, total = st.columns(3)
    monthly.metric("Mensualité", money(data["mensualite_cents"]))
    interest.metric("Coût des intérêts", money(data["cout_interets_cents"]))
    total.metric("Total remboursé", money(data["total_cents"]))
    st.caption(data["hypotheses"])
