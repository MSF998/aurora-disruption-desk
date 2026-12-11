"""Group rebooking state machine.

The LLM may help *extract* the user's plan ("me and Ananya on the 16:30, Rohan later") into assignments,
but validating the plan, holding seats and deciding whether `rebook` may run happen here, in code.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app import answers
from app.contract import ChatResponse, Citation, PendingAction
from app.disruption import current_segments, departure_delay_minutes, is_disrupted
from app.tools import airline_api

CHILD_MAX_AGE = 11          # "under 12"  (Conditions of Carriage §11.1)
COMPANION_MIN_AGE = 16


@dataclass
class RebookingDraft:
    stage: str = "options"                     # options | holding | confirm | done | failed
    assignments: dict[str, str] = field(default_factory=dict)   # pax_id -> flight_no
    hold_ids: list[str] = field(default_factory=list)
    holds: list[dict] = field(default_factory=list)
    targets: dict[str, str] = field(default_factory=dict)       # flight_no -> date
    origins: list[dict] = field(default_factory=list)           # segments being replaced

    def as_state(self) -> dict:
        return {"stage": self.stage, "assignments": dict(self.assignments), "hold_ids": list(self.hold_ids)}


def validate_plan(passengers: list[dict], assignments: dict[str, str],
                  current: dict[str, str] | None = None) -> list[str]:
    """Return problems ([] = ok): every child under 12 shares a flight with a passenger aged 16+ from the booking.

    current: pax_id -> flight_no for where passengers are now; those not in assignments stay there.
    """
    final = {**(current or {}), **assignments}
    ages = {p["pax_id"]: p["age"] for p in passengers}
    problems = []
    for p in passengers:
        flight = final.get(p["pax_id"])
        if p["age"] > CHILD_MAX_AGE or flight is None:
            continue
        if not any(f == flight and ages[other] >= COMPANION_MIN_AGE for other, f in final.items()):
            problems.append(f"{p['name']} (age {p['age']}) would be on {flight} with no passenger aged "
                            f"{COMPANION_MIN_AGE} or over from this booking (Conditions of Carriage §11).")
    return problems


def can_rebook(draft: RebookingDraft, user_confirmed: bool) -> bool:
    return draft.stage == "confirm" and bool(draft.hold_ids) and user_confirmed


# Voluntary changes, typed in from page 2 of each fare-rules document.
VOLUNTARY_CHANGE = {
    "Light": "€70 per passenger plus any fare difference; same-day changes are not permitted",
    "Classic": "€40 per passenger plus any fare difference; a same-day change is €30 per passenger",
    "Flex": "no change fee, but any fare difference applies; same-day changes are free",
}


def _reply(text: str, route: str = "workflow", citations: list | None = None) -> ChatResponse:
    return ChatResponse(reply=text, route=route, citations=citations or [])


def _voluntary(booking: dict, flight: dict) -> ChatResponse:
    family = booking["fare_family"]
    delay = departure_delay_minutes(flight)
    late = f"delayed {delay} minutes" if delay else flight["status"]
    source = Citation(source=f"Aurora_Fare_Rules_{family}.pdf", page=2)
    return _reply(f"{flight['flight_no']} is currently {late}. That is not a disruption (a delay must be 3 hours or "
                  f"more, Conditions of Carriage §9), so a change would be voluntary. On your {family} fare: "
                  f"{VOLUNTARY_CHANGE[family]}. I can't take payment here, so I haven't held or changed anything.",
                  citations=[source])


def plan(ref: str, booking: dict, session: dict, assignments: dict[str, str]) -> ChatResponse:
    passengers = booking["passengers"]
    segments = current_segments(booking)
    flights = {}
    for seg in segments.values():
        if seg["flight_no"] not in flights:
            flights[seg["flight_no"]] = answers.status_of(seg)
    movers = assignments or {p: None for p in segments}
    flown = [p for p in movers if segments[p].get("status") == "flown"
             or flights[segments[p]["flight_no"]]["status"] == "arrived"]
    if flown:
        session["pending"] = session["rebooking"] = None
        return _reply(f"{segments[flown[0]]['flight_no']} has already flown, so there is nothing to change on it.")
    disrupted = [p for p in movers if is_disrupted(flights[segments[p]["flight_no"]])]
    if not disrupted:
        session["pending"] = session["rebooking"] = None
        return _voluntary(booking, flights[segments[next(iter(movers))]["flight_no"]])

    origin = flights[segments[disrupted[0]]["flight_no"]]
    options = answers.search_options(origin, session)
    previous: RebookingDraft | None = session.get("rebooking")
    merged = {**(previous.assignments if previous and previous.stage != "done" else {}), **assignments}
    draft = session["rebooking"] = RebookingDraft(assignments=merged)
    session["pending"] = None

    if not assignments:
        draft.assignments = {}
        return _reply(f"{answers.describe(origin)} {answers.list_options(options)} Tell me who should go on which "
                      "flight, or say all of you on one.")

    by_flight = {}
    for option in options:
        by_flight.setdefault(option["flight_no"], option)
    unknown = sorted({f for f in merged.values() if f not in by_flight})
    if unknown:
        draft.assignments = {}
        return _reply(f"{', '.join(unknown)} is not an available option. {answers.list_options(options)}")
    not_disrupted = [p for p in merged if not is_disrupted(flights[segments[p]["flight_no"]])]
    if not_disrupted:
        draft.assignments = {}
        return _voluntary(booking, flights[segments[not_disrupted[0]]["flight_no"]])

    problems = validate_plan(passengers, merged, {p: s["flight_no"] for p, s in segments.items()})
    if problems:
        draft.assignments = {}
        return _reply("I can't make that change, even if you ask me to. " + " ".join(problems) +
                      " Put each child on the same flight as one of the adults.", route="refuse")

    names = {p["pax_id"]: p["name"] for p in passengers}
    held = []
    for flight_no in sorted(set(merged.values())):
        pax = [p for p in merged if merged[p] == flight_no]
        date = by_flight[flight_no]["date"]
        covered: set[str] = set()
        for hold in answers.live_holds(session):  # reuse what we already hold; the API has no release
            ids = set(hold["pax_ids"])
            if (hold["flight_no"], hold["date"]) == (flight_no, date) and ids <= set(pax) and not ids & covered:
                held.append(hold)
                covered |= ids
        draft.targets[flight_no] = date
        rest = [p for p in pax if p not in covered]
        if not rest:
            continue
        response = airline_api.hold_seats(ref, flight_no, date, rest)
        if response["http_status"] != 201:
            draft.stage = "failed"
            info = response["body"]
            left = info.get("seats_available")
            why = f"{flight_no} has only {left} seat(s) left" if left is not None else info.get("error", "unavailable")
            return _reply(f"I couldn't hold the seats: {why}. Nothing has been rebooked. "
                          f"{answers.list_options(answers.search_options(origin, session))}")
        held.append(response["body"])
        session["holds"].append(response["body"])

    draft.stage = "confirm"
    draft.holds = held
    draft.hold_ids = [h["hold_id"] for h in held]
    draft.origins = list({segments[p]["flight_no"]: segments[p] for p in merged}.values())
    session["pending"] = PendingAction(name="rebook", args={"hold_ids": draft.hold_ids, "assignments": merged})
    listing = "; ".join(f"{', '.join(names[p] for p in merged if merged[p] == f)} on {f} ({draft.targets[f]}, "
                        f"departing {answers.hhmm(by_flight[f]['scheduled_departure'])})" for f in draft.targets)
    staying = [names[p] for p in segments if p not in merged]
    note = f" Not being moved: {', '.join(staying)}." if staying else ""
    expires = min(h["expires_at"] for h in held)
    return _reply(f"Seats are held until {answers.hhmm(expires)} UTC: {listing}.{note} No change fee "
                  "or fare difference applies (Conditions of Carriage §9). Shall I rebook? Reply yes to confirm.")


def _fail(session: dict, why: str) -> ChatResponse:
    draft: RebookingDraft = session["rebooking"]
    draft.stage, draft.hold_ids = "failed", []
    session["pending"] = None
    session["holds"] = []  # whatever was held can no longer be trusted
    origin = answers.status_of(draft.origins[0])
    options = answers.search_options(origin, session)
    return _reply(f"I have not rebooked anyone: {why}. {answers.list_options(options)} "
                  "Tell me which you'd like and I'll hold seats again.")


def confirm(ref: str, session: dict) -> ChatResponse:
    draft: RebookingDraft = session["rebooking"]
    if not can_rebook(draft, True):
        session["pending"] = None
        return _reply("There is no plan waiting for confirmation.", route="clarify")
    for segment in draft.origins:
        if not is_disrupted(answers.status_of(segment)):
            return _fail(session, f"{segment['flight_no']} is no longer disrupted")
    for flight_no, date in draft.targets.items():
        flight = answers.status_of({"flight_no": flight_no, "date": date})
        if flight["status"] not in ("scheduled", "delayed"):
            return _fail(session, f"{flight_no} is now {flight['status']}")
    try:
        response = airline_api.rebook(ref, draft.hold_ids)
    except Exception:  # noqa: BLE001 - the outcome is unknown, so say exactly that
        session["pending"] = None
        draft.stage = "failed"
        return _reply("I couldn't confirm whether the rebooking went through. Please check your booking before "
                      "trying again.")
    if response["http_status"] != 201:
        return _fail(session, response["body"].get("error", "the airline system rejected it"))
    session["pending"] = None
    draft.stage = "done"
    session["holds"] = [h for h in session["holds"] if h["hold_id"] not in draft.hold_ids]
    done = response["body"]
    return _reply(f"Rebooked. Reference {done['rebooking_id']}: " +
                  ", ".join(f"{p} on {f}" for p, f in draft.assignments.items()) + ".")


def reshow(booking: dict, session: dict) -> ChatResponse:
    names = {p["pax_id"]: p["name"] for p in booking["passengers"]}
    plan = session["pending"].args["assignments"]
    listing = "; ".join(f"{', '.join(names[p] for p in plan if plan[p] == f)} on {f}" for f in sorted(set(plan.values())))
    return _reply(f"I'm still holding: {listing}. Nothing is booked yet. Reply yes to confirm, or tell me what to change.")


def cancel(session: dict) -> ChatResponse:
    session["pending"] = None
    if session.get("rebooking"):
        session["rebooking"] = None
    return _reply("Okay, I won't rebook. The held seats will lapse on their own.")
