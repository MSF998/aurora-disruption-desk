"""What the passenger sees: the conversation and nothing else.

    uv run streamlit run ui/passenger_app.py --server.port 8502

The booking comes from the link (?booking=K7QX2M), standing in for the airline app's signed-in context.
"""
from __future__ import annotations

import os
import uuid

import httpx
import streamlit as st

APP = os.getenv("APP_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="Aurora Air", page_icon="✈️", menu_items={})
st.markdown("<style>header, footer, [data-testid='stToolbar'] {visibility: hidden;}</style>", unsafe_allow_html=True)

booking = st.query_params.get("booking", "K7QX2M")
if st.session_state.get("booking") != booking:
    st.session_state.update(booking=booking, sid=f"pax-{uuid.uuid4().hex[:8]}", turns=[], pending=False)


def send(message: str) -> None:
    try:
        r = httpx.post(APP + "/chat", timeout=180, json={
            "session_id": st.session_state.sid, "message": message, "context": {"booking_ref": booking}})
        r.raise_for_status()
        data = r.json()
        reply, st.session_state.pending = data["reply"], bool(data.get("pending_action"))
    except httpx.HTTPError:
        reply = "Sorry, I can't reach the service right now. Please try again in a moment."
    st.session_state.turns.append((message, reply))


st.title("✈️ Aurora Air")
box = st.container()
if typed := st.chat_input("Ask about your flight"):
    send(typed)

with box:
    st.chat_message("assistant").markdown("Hello. I can help with your flight, rebooking, compensation and fare rules.")
    for message, reply in st.session_state.turns:
        st.chat_message("user").markdown(message)
        st.chat_message("assistant").markdown(reply)
    if st.session_state.pending:
        yes, no, _ = st.columns([2, 1, 5])
        yes.button("Yes, rebook", type="primary", on_click=send, args=("yes",))
        no.button("No", on_click=send, args=("no",))
