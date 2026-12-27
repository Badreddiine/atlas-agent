"""Éléments partagés. Aucune règle de droit ici : les services décident."""
import streamlit as st


def header(title, subtitle=""):
    st.header(title, divider="blue")
    if subtitle:
        st.caption(subtitle)


def cached(key, call):
    """Une lecture (donc une ligne d'audit) par visite d'écran, pas à chaque rechargement."""
    cache = st.session_state.setdefault("cache", {})
    if key not in cache:
        cache[key] = call()
    return cache[key]


def refresh():
    st.session_state.pop("cache", None)


def data_or_error(response):
    if response["status"] == "ok":
        return response["data"]
    st.error(response["message"])
    return None
