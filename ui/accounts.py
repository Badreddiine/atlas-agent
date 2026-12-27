import streamlit as st

from tools.card import block_card
from tools.common import money
from tools.views import view_accounts
from ui.common import cached, data_or_error, header, refresh
from ui.confirm import panel

CARD_STATUS = {"ACTIVE": "🟢 Active", "BLOCKED": "🔴 Bloquée"}


def account_cards(accounts):
    if not accounts:
        st.info("Aucun compte.")
        return
    for column, account in zip(st.columns(max(len(accounts), 2)), accounts):
        with column.container(border=True):
            st.metric(f"Compte {account['ref']}", money(account["balance_cents"]))
            st.caption(f"RIB •••• {account['rib'][-5:-1]}")  # 4 derniers chiffres


def _request_block(card_ref):
    response = block_card(st.session_state.ctx, card_ref)
    if response["status"] == "confirm":
        st.session_state.pending = response["data"]
    else:
        st.session_state.flash = response["message"]
    refresh()


def accounts():
    ctx = st.session_state.ctx
    header("Mes comptes et cartes")
    data = data_or_error(cached("accounts", lambda: view_accounts(ctx, ctx["user_id"])))
    if data is None:
        return
    account_cards(data["accounts"])
    st.subheader("Mes cartes")
    if "flash" in st.session_state:
        st.info(st.session_state.pop("flash"))
    for card in data["cards"]:
        with st.container(border=True):
            label, status, action = st.columns([3, 2, 2])
            label.write(f"💳 **{card['ref']}** · •••• {card['last4']}")
            status.write(CARD_STATUS[card["status"]])
            if card["status"] == "ACTIVE":
                action.button("Bloquer cette carte", key=f"block-{card['ref']}",
                              on_click=_request_block, args=(card["ref"],))
    panel()
