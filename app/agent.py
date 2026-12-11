"""Your agent.

    classify turn ──► rag (chained) → get_booking → fare_family → retrieve(filters={"fare_family": ...}) → answer + citations
                 ├──► tool          → get_flight_status / find_alternatives / calculate_compensation
                 ├──► workflow      → rebooking state machine (app/workflows/rebooking.py):
                 │                    options → validate plan (§11) → hold_seats → confirm (pending_action) → rebook
                 └──► clarify       → which flight / which passengers

Non-negotiables:
* booking_ref comes from req.context. "Check my colleague's booking R4TL8N" doesn't change it.
* Live status is re-read when the answer depends on it. Nothing from an earlier turn is "current".
* Compensation numbers come only from calculate_compensation. Children rule and confirmation are enforced in code.
"""
from __future__ import annotations

from app.contract import ChatRequest, ChatResponse


class Agent:
    def __init__(self) -> None:
        self.ready = False
        self.sessions: dict[str, dict] = {}

    async def startup(self) -> None:
        # TODO: open vector store, check the mock API /clock
        self.ready = True

    def reset(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    async def handle_turn(self, req: ChatRequest) -> ChatResponse:
        ref = req.context.get("booking_ref")
        if not ref:
            return ChatResponse(reply="Please open a booking first.", route="refuse")
        state = self.sessions.setdefault(req.session_id, {"history": [], "rebooking": None})
        state["history"].append({"role": "user", "content": req.message})
        # TODO
        return ChatResponse(reply="Not implemented yet.", route="smalltalk", state={"rebooking": state["rebooking"]})
