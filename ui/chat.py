import streamlit as st

from agent.loop import Turn, run_turn
from ui.common import header, refresh
from ui.confirm import panel


def _sources(sources):
    if sources:
        with st.expander("Extraits consultés"):
            for s in sources:
                st.markdown(f"**{s['source']}, {s['section']}** (score {s['score']:.2f})")
                st.text(s["text"])


def _intent(intent):
    if intent:
        st.caption(f"Classe indicative : {intent['label']} ({intent['model_version']})")


def chat():
    ctx = st.session_state.ctx
    header("Assistant", "Réponses tirées des documents Atlas Finance et de vos données.")
    history = st.session_state.history
    for m in history:
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            _intent(m.get("intent"))
            _sources(m.get("sources"))

    message = st.chat_input("Votre question")
    if message:
        _answer(ctx, message, history)
    panel()


def _answer(ctx, message, history):
    turn = Turn()
    stream = run_turn(ctx, message, history, turn)
    first = next(stream, "")  # remplit turn.question (masquée) avant tout affichage
    with st.chat_message("user"):
        st.markdown(turn.question)
    with st.chat_message("assistant"):
        st.write_stream(chunk for part in ([first], stream) for chunk in part)
        _intent(turn.intent)
        _sources(turn.sources)
    history.append({"role": "user", "content": turn.question})
    history.append({"role": "assistant", "content": turn.answer,
                    "from_docs": bool(turn.sources), "sources": turn.sources,
                    "intent": turn.intent})
    if turn.confirmation:
        st.session_state.pending = turn.confirmation
    refresh()  # l'assistant a pu créer une réclamation ou une demande de blocage
