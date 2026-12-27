import streamlit as st

from tools.complaint import create_complaint
from tools.views import view_complaints
from ui.common import cached, data_or_error, header, refresh

CATEGORIES = ["FRAUDE", "FRAIS", "CARTE", "CREDIT", "COMPTE", "AUTRE"]


def complaint_block(client_id):
    """Formulaire et liste pour un client ; le service vérifie le droit sur client_id."""
    ctx = st.session_state.ctx
    with st.form(f"complaint-{client_id}", clear_on_submit=True):
        category = st.selectbox("Catégorie", CATEGORIES, index=None, placeholder="Choisir")
        description = st.text_area("Description", max_chars=2000,
                                   help="N'écrivez ni numéro de carte ni RIB.")
        submitted = st.form_submit_button("Déposer la réclamation", type="primary")
    if submitted:
        response = create_complaint(ctx, category, description, client_id)
        if response["status"] == "ok":
            st.success(f"{response['message']} Référence : {response['data']['complaint_ref']}")
            refresh()
        elif not category or not description.strip():
            st.error("Choisissez une catégorie et décrivez le problème.")
        else:
            st.error(response["message"])
    rows = data_or_error(cached(f"complaints-{client_id}",
                                lambda: view_complaints(ctx, client_id)))
    if rows:
        st.dataframe([{"Référence": r["ref"], "Catégorie": r["category"],
                       "Description": r["description"], "Statut": r["status"]} for r in rows],
                     hide_index=True, use_container_width=True)
    elif rows == []:
        st.info("Aucune réclamation.")


def complaints():
    header("Mes réclamations")
    complaint_block(st.session_state.ctx["user_id"])
