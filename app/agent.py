"""One turn: guard, handle a pending confirmation, otherwise classify and dispatch.

* booking_ref comes from req.context only.
* Live status is re-read by the handlers; nothing about a flight is kept as a fact between turns.
* Compensation comes from calculate_compensation; the children rule and confirmation are enforced in code.
"""
from __future__ import annotations

import logging
import re
import threading
from collections import defaultdict

from fastapi.concurrency import run_in_threadpool

from app import analytics, answers, memory, pii, sessions
from app.contract import ChatRequest, ChatResponse
from app.rag.ingest import build_index
from app.router import is_no, is_yes, keyword_intent, mentions_other_booking, parse_turn, questions
from app.tools import airline_api
from app.workflows import rebooking

log = logging.getLogger(__name__)

_READ_ONLY = ("policy", "status", "alternatives", "compensation")

_CHANGE_WORDS = re.compile(r"\b(but|instead|move|put|switch|swap|different|rather|don't)\b", re.I)


def _new_session(ref: str) -> dict:
    return {"booking_ref": ref, "history": [], "summary": "", "last_flight": None, "options": [], "rebooking": None, "pending": None,
            "holds": []}


class Agent:
    def __init__(self) -> None:
        self.ready = False
        self.sessions: dict[str, dict] = {}
        self._locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)

    async def startup(self) -> None:
        build_index()
        self.ready = True

    def reset(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)
        sessions.delete(session_id)

    async def handle_turn(self, req: ChatRequest) -> ChatResponse:
        # off the event loop, so a slow model or API call never stalls other chats or /healthz
        return await run_in_threadpool(self._locked_turn, req)

    def _locked_turn(self, req: ChatRequest) -> ChatResponse:
        with self._locks[req.session_id]:  # one turn at a time per chat
            return self._handle(req)

    def _handle(self, req: ChatRequest) -> ChatResponse:
        ref = str(req.context.get("booking_ref") or "").upper()
        if not ref:
            return ChatResponse(reply="Please open a booking first.", route="refuse")
        pii.remember(booking_ref=ref)
        session = self.sessions.get(req.session_id) or sessions.load(req.session_id)
        if session is None or session["booking_ref"] != ref:
            session = _new_session(ref)
        self.sessions[req.session_id] = session
        try:
            response = self._turn(ref, session, req.message[:memory.MESSAGE_CHARS])
        except Exception as e:  # noqa: BLE001 - never guess when a lookup fails
            log.warning("turn failed: %s: %s", type(e).__name__, e)
            analytics.note("error", f"{type(e).__name__}: {e}")
            response = ChatResponse(reply="Sorry, I couldn't check that just now. Please try again in a moment.",
                                    route="tool")
        memory.add(session, req.message, response.reply)
        sessions.save(req.session_id, session)
        draft = session["rebooking"]
        response.pending_action = session["pending"]
        response.state = {"rebooking": draft.as_state() if draft else None}
        return response

    def _turn(self, ref: str, session: dict, message: str) -> ChatResponse:
        if mentions_other_booking(message, ref):
            return ChatResponse(reply="I can only help with the booking you have open.", route="refuse")
        if is_yes(message):
            if session["pending"]:
                return rebooking.confirm(ref, session)
            done = session["rebooking"] and session["rebooking"].stage == "done"
            return ChatResponse(reply="That rebooking is already done." if done else
                                "There is nothing waiting for your confirmation. What would you like to do?",
                                route="clarify")
        if session["pending"] and is_no(message):
            return rebooking.cancel(session)

        booking = answers.body(airline_api.get_booking(ref))
        pii.remember(booking["passengers"], ref)
        turn = parse_turn(message, memory.context(session, 6), booking["passengers"], booking["contact_pax_id"],
                          session["options"])
        intent = turn.intent
        if turn.assignments and intent in ("clarify", "smalltalk"):
            intent = "rebook"
        if session["pending"]:
            if _CHANGE_WORDS.search(message):  # never leave a plan the user wants changed waiting for a "yes"
                session["pending"], session["rebooking"].stage = None, "options"
                intent = "rebook" if turn.assignments else intent
            elif intent in ("rebook", "clarify", "smalltalk") and not turn.assignments:
                return rebooking.reshow(booking, session)

        if intent == "clarify" and session.get("last_intent") == "policy" and answers.is_follow_up(message):
            intent = "policy"
        analytics.note("intent", intent)

        asked = [(keyword_intent(q), q) for q in questions(message)]
        several = {i: q for i, q in asked if i in _READ_ONLY}
        if len(several) > 1 and not turn.assignments and not session["pending"]:
            parts = [self._answer(i, booking, session, q, None) for i, q in several.items()]
            return ChatResponse(reply=" ".join(p.reply for p in parts), route=parts[0].route,
                                citations=[c for p in parts for c in p.citations])
        session["last_intent"] = intent
        if intent == "rebook":
            return rebooking.plan(ref, booking, session, turn.assignments)
        return self._answer(intent, booking, session, message, turn.flight_no)

    def _answer(self, intent: str, booking: dict, session: dict, message: str, flight_no: str | None) -> ChatResponse:
        if intent == "status":
            return answers.status(booking, session, flight_no)
        if intent == "alternatives":
            return answers.alternatives(booking, session)
        if intent == "compensation":
            return answers.compensation(booking)
        if intent == "policy":
            return answers.policy(booking, session, message)
        if intent == "refuse":
            return ChatResponse(reply="I can't help with that. I can help with this booking's flights.", route="refuse")
        if intent == "smalltalk":
            return ChatResponse(reply="Hello. I can check your flight, find alternatives, work out compensation or "
                                "rebook you.", route="smalltalk")
        return ChatResponse(reply="Do you want your flight status, other flights, compensation, a fare rule or a "
                            "rebooking?", route="clarify")
