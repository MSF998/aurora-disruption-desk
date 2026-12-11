"""Test console for the disruption desk. A tester's tool: it talks to /chat, and uses the mock API's /admin
routes to change the world (the bot itself never does).

    uv run streamlit run ui/streamlit_app.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import httpx
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import analytics  # noqa: E402

APP = os.getenv("APP_URL", "http://127.0.0.1:8000")
MOCK = os.getenv("MOCK_API_URL", "http://127.0.0.1:9000")
BOOKINGS = {"K7QX2M": "Nair family, Light, 2 adults + child (9)", "R4TL8N": "Daniel Okafor, Classic",
            "W2PZ5K": "Lena Fischer, Flex"}
FLIGHTS = {"AU207": "2026-12-10", "AU209": "2026-12-10", "AU211": "2026-12-10", "AU213": "2026-12-11",
           "AU414": "2026-12-10"}
EXAMPLES = "What's the status of my flight? · Do I pay a change fee? · What other flights are there? · " \
           "Me and Ananya on AU209, Rohan on AU211 · yes · What compensation do we get?"


def new_chat() -> None:
    st.session_state.sid = f"ui-{uuid.uuid4().hex[:8]}"
    st.session_state.turns = []


def admin(path: str, body: dict, done: str) -> None:
    try:
        httpx.post(MOCK + path, json=body, timeout=10).raise_for_status()
        st.toast(done)
        analytics.record("world_change", session_id=st.session_state.sid, path=path, body=body)
    except httpx.HTTPError as e:
        st.error(f"Mock API call failed: {e}")


def send(message: str) -> None:
    try:
        r = httpx.post(APP + "/chat", timeout=180, json={
            "session_id": st.session_state.sid, "message": message,
            "context": {"booking_ref": st.session_state.booking}})
        r.raise_for_status()
        st.session_state.turns.append((message, r.json()))
    except httpx.HTTPError as e:
        st.error(f"Chat service call failed: {e}")


st.set_page_config(page_title="Aurora disruption desk", layout="wide")
if "sid" not in st.session_state:
    new_chat()

with st.sidebar:
    st.selectbox("Booking", list(BOOKINGS), key="booking", format_func=lambda r: f"{r}: {BOOKINGS[r]}",
                 on_change=new_chat)
    st.button("New chat", key="new", on_click=new_chat, width="stretch")

    st.subheader("Change the world")
    flight = st.selectbox("Flight", list(FLIGHTS), key="flight")
    cause = st.selectbox("Cause", ["TECH", "CREW", "OPS", "WX", "ATC", "SEC", "BIRD", "MED"], key="cause")
    path = f"/admin/flights/{flight}/{FLIGHTS[flight]}"
    if st.button("Cancel this flight", key="cancel", width="stretch"):
        admin(path, {"status": "cancelled", "cause_code": cause}, f"{flight} cancelled ({cause})")
    seats = st.number_input("Seats left", 0, 50, 0, key="seats")
    if st.button("Set seats", key="set_seats", width="stretch"):
        admin(path, {"seats_available": int(seats)}, f"{flight} has {seats} seat(s)")
    if st.button("Advance clock 11 minutes (expire holds)", key="advance", width="stretch"):
        admin("/admin/clock/advance", {"minutes": 11}, "Clock advanced 11 minutes")
    if st.button("Reset flights and bookings", key="reset", width="stretch"):
        admin("/admin/reset", {}, "Mock airline reset")
        new_chat()

st.title("Aurora disruption desk")
st.caption(f"Try: {EXAMPLES}")

box = st.container()
typed = st.chat_input("Message the assistant")
if typed:
    send(typed)

with box:
    for message, reply in st.session_state.turns:
        st.chat_message("user").markdown(message)
        with st.chat_message("assistant"):
            st.markdown(reply["reply"])
            tools = ", ".join(c["name"] for c in reply["tool_calls"]) or "none"
            st.caption(f"route: {reply['route']} · tools: {tools}")
            for c in reply["citations"]:
                st.caption(f"source: {c['source']} p.{c['page']}")
            with st.expander("Trace and state"):
                st.json({k: reply.get(k) for k in ("tool_calls", "pending_action", "state")}, expanded=False)

    last = st.session_state.turns[-1][1] if st.session_state.turns else {}
    if last.get("pending_action"):
        yes, no, _ = st.columns([1, 1, 6])
        yes.button("Yes, rebook", key="yes", type="primary", on_click=send, args=("yes",))
        no.button("No", key="no", on_click=send, args=("no",))
