"""Boutons de double confirmation : le seul chemin vers le blocage d'une carte."""
import streamlit as st

from tools.card import cancel_block, confirm_block
from ui.common import refresh


def _apply(response):
    """Met à jour la demande en attente et écrit le résultat dans la conversation."""
    if response["status"] == "confirm":
        st.session_state.pending = response["data"]
        return
    st.session_state.pop("pending", None)
    st.session_state.flash = response["message"]
    refresh()
    st.session_state.history.append({"role": "assistant", "content": response["message"]})


def _confirm(confirmation_id, step):
    _apply(confirm_block(st.session_state.ctx, confirmation_id, step))


def _cancel(confirmation_id):
    _apply(cancel_block(st.session_state.ctx, confirmation_id))


def panel():
    pending = st.session_state.get("pending")
    if not pending:
        return
    request, step = pending["confirmation_id"], pending["step"]
    card = f"{pending['card_ref']} (finit par {pending['last4']})"
    with st.container(border=True):
        if step == 1:
            st.write(f"Étape 1 sur 2 : bloquer la carte {card} ?")
        else:
            st.warning(f"Étape 2 sur 2 : le blocage de {card} est définitif.")
        left, right = st.columns(2)
        # Les deux boutons de confirmation sont à des places différentes (double-clic).
        confirm_column, cancel_column = (left, right) if step == 1 else (right, left)
        confirm_column.button("Continuer" if step == 1 else "Bloquer définitivement",
                              key=f"confirm-{request}-{step}", on_click=_confirm,
                              args=(request, step))
        cancel_column.button("Annuler", key=f"cancel-{request}-{step}", on_click=_cancel,
                             args=(request,))
