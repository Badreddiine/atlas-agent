import streamlit as st

from database import db
from rag.ingest import indexes
from tools.card import cancel_session_requests
from ui.accounts import accounts
from ui.advisor import clients
from ui.chat import chat
from ui.common import refresh
from ui.complaints import complaints
from ui.compliance import audit
from ui.loan import simulator
from ui.login import login

# Écrans proposés par rôle. Masquer un écran n'est pas un contrôle : les services vérifient.
PAGES = {
    "client": {"Assistant": chat, "Mes comptes": accounts, "Simulateur": simulator,
               "Réclamations": complaints},
    "conseiller": {"Clients affectés": clients, "Assistant": chat, "Simulateur": simulator},
    "conformite": {"Audit": audit, "Assistant": chat, "Simulateur": simulator},
}
ROLE_LABELS = {"client": "Client", "conseiller": "Conseiller", "conformite": "Conformité"}


def logout():
    cancel_session_requests(st.session_state.ctx)
    st.session_state.clear()


st.set_page_config(page_title="Atlas Finance", page_icon="🏦", layout="wide")

if not db.DB_PATH.exists():
    st.error("Base absente. Lancez : python -m database.seed")
    st.stop()
with st.spinner("Chargement des documents..."):
    indexes()  # une seule fois par processus : évite l'attente à la première question

if "ctx" not in st.session_state:
    login()
else:
    role = st.session_state.ctx["role"]
    pages = PAGES.get(role, {})  # rôle inconnu : aucun écran
    with st.sidebar:
        st.title("🏦 Atlas Finance")
        st.write(f"**{st.session_state.user_name}**")
        st.caption(f"Espace {ROLE_LABELS.get(role, 'inconnu')}")
        page = st.radio("Navigation", list(pages), on_change=refresh, label_visibility="collapsed")
        st.button("Se déconnecter", on_click=logout, use_container_width=True)
    if page:
        pages[page]()
