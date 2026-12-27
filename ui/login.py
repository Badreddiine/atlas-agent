import streamlit as st

from security.auth import sign_in


def login():
    _, middle, _ = st.columns([1, 2, 1])
    with middle:
        st.title("🏦 Atlas Finance")
        st.caption("Banque fictive : démonstration, aucune donnée réelle.")
        with st.form("login", clear_on_submit=True):
            st.subheader("Connexion à votre espace")
            name = st.text_input("Identifiant")
            password = st.text_input("Mot de passe", type="password")
            submitted = st.form_submit_button("Se connecter", type="primary",
                                              use_container_width=True)
        st.caption("🔒 Atlas Finance ne demande jamais votre mot de passe par message.")
        if not submitted:
            return
        ctx = sign_in(name.strip(), password)
        if ctx is None:
            st.error("Identifiant ou mot de passe incorrect.")
            return
        st.session_state.update(ctx=ctx, user_name=name.strip(), history=[])
        st.rerun()
