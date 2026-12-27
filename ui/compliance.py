import streamlit as st

from tools.views import AUDIT_LIMIT, view_audit
from ui.common import cached, data_or_error, header, refresh

DECISIONS = ["ok", "denied", "confirm", "error"]


def audit():
    ctx = st.session_state.ctx
    header("Journal d'audit", f"Cibles masquées. {AUDIT_LIMIT} derniers événements.")
    st.button("Actualiser", on_click=refresh)
    rows = data_or_error(cached("audit", lambda: view_audit(ctx)))
    if rows is None:
        return
    for column, (label, decision) in zip(st.columns(3), (
            ("Événements", None), ("Refus", "denied"), ("Erreurs", "error"))):
        column.metric(label, sum(decision in (None, r["decision"]) for r in rows))
    chosen = st.multiselect("Décision", DECISIONS, placeholder="Toutes")
    st.dataframe([{"Date (UTC)": r["at"][:19].replace("T", " "), "Acteur": r["actor"] or "inconnu",
                   "Action": r["action"], "Cible": r["masked_target"],
                   "Décision": r["decision"], "Corrélation": r["correlation_id"][:8]}
                  for r in rows if not chosen or r["decision"] in chosen],
                 hide_index=True, use_container_width=True)
