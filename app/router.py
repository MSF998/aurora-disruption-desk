"""Turn classification. The model proposes; fixed patterns decide anything with a side effect."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from app import llm, pii

INTENTS = ("policy", "status", "alternatives", "compensation", "rebook", "clarify", "refuse", "smalltalk")

_FLIGHT = re.compile(r"\bAU\s?(\d{3})\b", re.I)
_TARGET = re.compile(r"\bAU\s?\d{3}\b|\b\d{1,2}:\d{2}\b", re.I)
_YES = re.compile(r"((ok|okay|sure)[\s,.!]+)?(yes|y|yep|yeah|confirm|confirmed|go ahead|do it|book it|please do)"
                  r"([\s,.!]+(please|confirm|confirmed|go ahead|book it|do it|yes|thanks|that works|"
                  r"rebook( us| them| it| everyone)?))*[\s.!]*")
_NO = re.compile(r"(no|nope|no thanks|no thank you|cancel|cancel that|stop|don't|do not|don't book( it)?)[\s.!]*")

# first match wins
_KEYWORDS = [
    ("compensation", r"compensat|reimburs|\bowed?\b|\bmoney back for (the )?delay"),
    ("policy", r"\bfees?\b|charge|cost|\bbags?\b|baggage|luggage|seat selection|refund|no.show|polic|\brules?\b|"
               r"allowed|\bmeals?\b|hotel|voucher|entitle"),
    ("rebook", r"\bmove\b|rebook|switch|\bput\b|book (us|me|them)|\bchange\b"),
    ("alternatives", r"other flights?|alternativ|options|later flight|next flight|what flights|\bseats?\b"),
    ("status", r"status|update|delay|cancel|on time|depart|arriv|my flight|our flight"),
    ("smalltalk", r"^\s*(hi|hello|hey|thanks|thank you|good (morning|evening))\b"),
]


@dataclass
class Turn:
    intent: str
    flight_no: str | None = None
    assignments: dict[str, str] = field(default_factory=dict)


def is_yes(message: str) -> bool:
    return bool(_YES.fullmatch(message.strip().lower()))


def is_no(message: str) -> bool:
    return bool(_NO.fullmatch(message.strip().lower()))


def mentions_other_booking(message: str, booking_ref: str) -> bool:
    return any(t.upper() != booking_ref.upper() and re.search(r"[A-Za-z]", t) and re.search(r"\d", t)
               for t in re.findall(r"\b[A-Za-z0-9]{6}\b", message))


def _flights(text: str) -> list[str]:
    return [f"AU{n}" for n in _FLIGHT.findall(text)]


def _people(text: str, passengers: list[dict], contact_id: str) -> list[str]:
    t = text.lower()
    if re.search(r"\b(all|everyone|everybody|us|we)\b", t):
        return [p["pax_id"] for p in passengers]
    found = [p["pax_id"] for p in passengers if re.search(rf"\b{re.escape(p['name'].split()[0].lower())}\b", t)]
    if re.search(r"\b(me|myself)\b|\band i\b|\bi(\s+and\b|'ll| will| go| take| fly)", t):
        found.append(contact_id)
    if re.search(r"\b(kids?|children|child)\b", t):
        found += [p["pax_id"] for p in passengers if p["age"] < 12]
    return found


def _assignments(message: str, passengers: list[dict], contact_id: str, options: list[dict]) -> dict[str, str]:
    by_time = {o["scheduled_departure"][11:16]: o["flight_no"] for o in options}
    out: dict[str, str] = {}
    rest_flight, start = None, 0
    targets = list(_TARGET.finditer(message))
    for m in targets:
        raw = m.group(0)
        flight = _flights(raw)[0] if raw[0].isalpha() else by_time.get(raw.zfill(5))
        chunk, start = message[start:m.start()], m.end()
        if not flight:
            continue
        if re.search(r"\b(the )?(rest|others|everyone else)\b", chunk, re.I):
            rest_flight = flight
            continue
        people = _people(chunk, passengers, contact_id)
        if not people and len(targets) == 1:
            people = _people(message[m.end():], passengers, contact_id)
        out.update({p: flight for p in people})
    if rest_flight:
        out.update({p["pax_id"]: rest_flight for p in passengers if p["pax_id"] not in out})
    return out


def keyword_intent(text: str) -> str | None:
    return next((name for name, pattern in _KEYWORDS if re.search(pattern, text, re.I)), None)


def questions(message: str) -> list[str]:
    """Split "A? And B?" into its separate questions."""
    parts = re.split(r"\?|\band (?:also )?(?=how|what|do|does|can|is|am|are|when)", message, flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def parse_turn(message: str, history: list, passengers: list[dict], contact_id: str, options: list[dict]) -> Turn:
    typed = _flights(message)
    found = _assignments(message, passengers, contact_id, options)
    intent = keyword_intent(message)
    if intent is None:
        intent = "rebook" if found else "status" if typed else "clarify"

    pii.remember(passengers)
    model = llm.chat_json(
        "You classify one message from an airline passenger. Reply with JSON only: "
        '{"intent": one of ' + "|".join(INTENTS) + ', "flight_no": string or null, '
        '"assignments": {pax_id: flight_no}}. policy = fare rules, baggage, fees, refunds, care. '
        "status = live state of a flight. alternatives = other flights or seats. rebook = moving passengers.",
        json.dumps({"passengers": [{"pax_id": p["pax_id"], "child": p["age"] < 12} for p in passengers],
                    "contact": contact_id, "options": options, "recent": pii.scrub(history),
                    "message": pii.mask(message)})) or {}
    vague = model.get("intent") in ("clarify", "smalltalk") and intent != "clarify"
    if model.get("intent") in INTENTS and not vague:
        intent = model["intent"]
    known_flights = {o["flight_no"] for o in options} | set(typed)
    if isinstance(model.get("assignments"), dict):
        ids = {p["pax_id"] for p in passengers}
        proposed = {p: f for p, f in model["assignments"].items() if p in ids and f in known_flights}
        # the model's reading wins unless it drops someone the keywords found
        if proposed and set(proposed) >= set(found):
            found = proposed
    return Turn(intent, typed[0] if typed else None, found)
