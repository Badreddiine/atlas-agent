import streamlit as st

from tools.views import list_clients, view_accounts
from ui.accounts import account_cards
from ui.common import cached, data_or_error, header
from ui.complaints import complaint_block


def clients():
    ctx = st.session_state.ctx
    header("Mes clients affectés", "Le blocage d'une carte est réservé à son titulaire.")
    rows = data_or_error(cached("clients", lambda: list_clients(ctx)))
    if not rows:
        if rows == []:
            st.info("Aucun client affecté.")
        return
    names = {r["id"]: r["login"] for r in rows}
    client_id = st.selectbox("Client", list(names), format_func=names.get, index=None,
                             placeholder="Choisir un client")
    if client_id is None:
        return
    data = data_or_error(cached(f"accounts-{client_id}", lambda: view_accounts(ctx, client_id)))
    if data is None:
        return
    st.subheader("Comptes")
    account_cards(data["accounts"])
    st.subheader("Réclamations")
    complaint_block(client_id)
