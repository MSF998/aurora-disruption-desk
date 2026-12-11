"""Live-state and money replies. Every status, seat count and amount here is written from a template."""
from __future__ import annotations

import datetime as dt
import json
import re

from app import llm, memory, pii, prompts
from app.contract import ChatResponse, Citation
from app.disruption import current_segments, departure_delay_minutes, disrupted_segments, is_disrupted
from app.rag.ingest import page_lines
from app.rag.retrieve import retrieve
from app.tools import airline_api
from app.tools.compensation import arrival_delay_minutes, calculate_compensation

COMP_DOC = "Aurora_Compensation_Policy_2026.pdf"


class ApiError(Exception):
    pass


def body(response: dict) -> dict:
    if response["http_status"] >= 300:
        raise ApiError(response["body"])
    return response["body"]


def status_of(segment: dict) -> dict:
    return body(airline_api.get_flight_status(segment["flight_no"], segment["date"]))


def hhmm(ts: str) -> str:
    return ts[11:16]


def describe(f: dict) -> str:
    head = f"{f['flight_no']} ({f['origin']}→{f['destination']}, {f['date']})"
    if f["status"] == "cancelled":
        cause = f" (cause {f['cause_code']})" if f.get("cause_code") else ""
        return f"{head} is cancelled{cause}."
    if f["status"] == "arrived":
        return f"{head} has arrived, at {hhmm(f.get('actual_arrival') or f['scheduled_arrival'])} local time."
    if f["status"] == "delayed" and f.get("estimated_departure"):
        arrival = f" and arrival {hhmm(f['estimated_arrival'])}" if f.get("estimated_arrival") else ""
        return (f"{head} is delayed by {departure_delay_minutes(f)} minutes: departure now "
                f"{hhmm(f['estimated_departure'])} (was {hhmm(f['scheduled_departure'])}){arrival}, local times.")
    if f["status"] == "delayed":
        return (f"{head} is delayed, but a new departure time has not been published yet (scheduled "
                f"{hhmm(f['scheduled_departure'])} local time).")
    return (f"{head} is {f['status']}: departs {hhmm(f['scheduled_departure'])}, "
            f"arrives {hhmm(f['scheduled_arrival'])}, local times.")


def status(booking: dict, session: dict, flight_no: str | None) -> ChatResponse:
    if flight_no:
        date = next((s["date"] for s in reversed(booking["segments"]) if s["flight_no"] == flight_no), None)
        segments = [{"flight_no": flight_no, "date": date}]
    else:
        unique = {(s["flight_no"], s["date"]): s for s in current_segments(booking).values()}
        segments = list(unique.values())
    try:
        flights = [status_of(s) for s in segments]
    except ApiError:
        if not flight_no or airline_api.get_clock() is None:
            raise
        return ChatResponse(reply=f"I can't find flight {flight_no}. Please check the number.", route="tool")
    lines = [describe(f) for f in flights]
    if any(is_disrupted(f) for f in flights):
        lines.append("You can be moved to another flight with no change fee or fare difference "
                     "(Conditions of Carriage §9). Ask me for the options.")
    session["last_flight"] = flights[0]["flight_no"]
    return ChatResponse(reply=" ".join(lines), route="tool")


def search_options(flight: dict, session: dict) -> list[dict]:
    """Bookable flights on the same day and the next, excluding the flight being replaced."""
    day = dt.date.fromisoformat(flight["date"])
    options: list[dict] = []
    for date in (day, day + dt.timedelta(days=1)):
        found = airline_api.find_alternatives(flight["origin"], flight["destination"], date.isoformat())
        options += [o for o in found["flights"]
                    if (o["flight_no"], o["date"]) != (flight["flight_no"], flight["date"])]
    if session.get("holds"):  # seats this chat is already holding are still available to this booking
        for hold in live_holds(session):
            for o in options:
                if (o["flight_no"], o["date"]) == (hold["flight_no"], hold["date"]):
                    o["seats_available"] += len(hold["pax_ids"])
    session["options"] = options
    return options


def live_holds(session: dict) -> list[dict]:
    def active(hold: dict) -> bool:
        r = airline_api.get_hold(session["booking_ref"], hold["hold_id"])
        return r["http_status"] == 200 and r["body"]["status"] == "active"

    session["holds"] = [h for h in session["holds"] if active(h)]
    return session["holds"]


def list_options(options: list[dict]) -> str:
    if not options:
        return "I found no bookable flights today or tomorrow."
    return "Options: " + "; ".join(
        f"{o['flight_no']} on {o['date']} departing {hhmm(o['scheduled_departure'])}, arriving "
        f"{hhmm(o['scheduled_arrival'])}, {o['seats_available']} seat(s)" for o in options) + "."


def alternatives(booking: dict, session: dict) -> ChatResponse:
    segments = current_segments(booking)
    flights = [status_of(s) for s in {(s["flight_no"], s["date"]): s for s in segments.values()}.values()]
    flight = next((f for f in flights if is_disrupted(f)), flights[0])
    options = search_options(flight, session)
    reply = f"{describe(flight)} {list_options(options)}"
    group = len(booking["passengers"])
    if any(o["seats_available"] < group for o in options):
        reply += (f" Not every flight can take all {group} of you. If you split up, each child under 12 must be "
                  "with someone aged 16 or over from this booking.")
    return ChatResponse(reply=reply, route="tool")


def _compensation_for(original: dict, rerouting: dict | None, flights: dict, size: int) -> tuple[dict, int | None] | None:
    def live(segment: dict) -> dict:
        key = (segment["flight_no"], segment["date"])
        if key not in flights:
            flights[key] = status_of(segment)
        return flights[key]

    first = live(original)
    cancelled = original["status"] == "cancelled" or first["status"] == "cancelled"
    if rerouting:
        new = live(rerouting)
        arrival = new.get("actual_arrival") or new.get("estimated_arrival") or new["scheduled_arrival"]
    elif cancelled:
        arrival = None
    elif first["status"] in ("delayed", "arrived"):
        arrival = first.get("actual_arrival") or first.get("estimated_arrival")
    else:
        return None
    delay = arrival_delay_minutes(first["scheduled_arrival"], arrival) if arrival else None

    notice = None
    if cancelled:
        told = first.get("disruption_notified_at") or airline_api.get_clock()["now"]
        notice = arrival_delay_minutes(told, first["scheduled_departure"]) / 1440
    result = calculate_compensation(first["great_circle_km"], "cancellation" if cancelled else "delay",
                                    first.get("cause_code"), delay, rerouting is not None, notice, size)
    flown = rerouting or first
    planned = arrival is not None and not live(flown).get("actual_arrival")
    return result, delay, planned


def compensation(booking: dict) -> ChatResponse:
    groups: dict[tuple, tuple[dict, dict | None, list[str]]] = {}
    names = {p["pax_id"]: p["name"] for p in booking["passengers"]}
    for pax, (original, rerouting) in disrupted_segments(booking).items():
        key = tuple((s["flight_no"], s["date"]) if s else None for s in (original, rerouting))
        groups.setdefault(key, (original, rerouting, []))[2].append(names[pax])

    flights: dict = {}
    lines, pages = [], set()
    for original, rerouting, people in groups.values():
        found = _compensation_for(original, rerouting, flights, len(people))
        who = ", ".join(people)
        if found is None:
            lines.append(f"{who}: nothing is payable on the current status of {original['flight_no']}.")
            continue
        r, delay, planned = found
        pages.update(int(ref.split(".")[1]) for ref in r["policy_refs"])
        on = f" on {rerouting['flight_no']}" if rerouting else ""
        late = f", arrival {delay} minutes after the original time" if delay is not None else ""
        if r["eur_per_passenger"] is None:
            lines.append(f"{who}{on}: the amount is not yet determined, because {r['reason']}.")
            continue
        line = f"{who}{on}: €{r['eur_per_passenger']} each, €{r['eur_total']} in total ({r['reason']}{late})."
        if r["provisional"] and r["eur_per_passenger"]:
            line += (f" This is provisional: it is halved to €{r['base_eur'] // 2} if you are rerouted and arrive "
                     "within the band's time limit of the original arrival.")
        elif planned and r["eur_per_passenger"]:
            line += " This uses the planned arrival time, so it is provisional until the flight lands."
        lines.append(line)
    cites = [Citation(source=COMP_DOC, page=p) for p in sorted(pages)]
    refs = f" (Compensation Policy p.{', p.'.join(map(str, sorted(pages)))})" if pages else ""
    return ChatResponse(reply=" ".join(lines) + refs, route="tool", citations=cites)


CONDITIONS_DOC = "Aurora_Conditions_of_Carriage_2026.pdf"
_CHANGE = r"chang|rebook|switch|refund|\bfees?\b|fare difference|cancel"
MAX_QUOTES = 4
_GAP = chr(10) * 2
_SUMMARY = r"\bbags?\b|baggage|luggage|\bfees?\b|refund|seat|no.show|chang"


_FOLLOW_UP = r"^\s*(and|what about|how about|also)\b|\b(that|those|them)\b"


def is_follow_up(message: str) -> bool:
    return bool(re.search(_FOLLOW_UP, message, re.I))


def _cite(hit: dict) -> Citation:
    return Citation(source=hit["source"], page=hit["page"], section=hit["section"] or None, chunk_id=hit["chunk_id"])


def _quote(hit: dict) -> str:
    lines = [ln for ln in hit["text"].splitlines()
             if not ln.startswith("Aurora Air |") and not re.fullmatch(r"Page \d+ of \d+", ln.strip())]
    return " ".join(" ".join(lines).split())[:900]


def policy(booking: dict, session: dict, message: str) -> ChatResponse:
    family = booking["fare_family"]
    filters = {"fare_family": [family, None]}
    if is_follow_up(message) and session.get("last_question"):
        message = f"{session['last_question']} {message}"
    else:
        session["last_question"] = pii.mask(message)
    changing = bool(re.search(_CHANGE, message, re.I)) and not re.search(r"\bbags?\b|baggage|luggage|seat", message, re.I)

    if changing:
        segments = {(s["flight_no"], s["date"]): s for s in current_segments(booking).values()}
        disrupted = next((f for f in map(status_of, segments.values()) if is_disrupted(f)), None)
        if disrupted:
            hits = retrieve("cancellations delays rebooking: change fees and fare differences do not apply",
                            {"doc_type": "conditions"}, top_k=6)
            section = next(h for h in hits if h["source"] == CONDITIONS_DOC and h["page"] == 3)
            return ChatResponse(
                reply=(f"{describe(disrupted)} Because this is a disruption, the change fees and fare differences in "
                       f"your {family} fare rules do not apply. You may take the next available flight, a later "
                       "flight within 7 days, or a refund of the unused ticket (Conditions of Carriage §9, p.3)."),
                route="rag", citations=[_cite(section)])

    hits = retrieve(message, filters, top_k=6)
    numbered: dict[str, tuple[str, dict]] = {}
    for hit in hits:
        for line in page_lines(hit["source"], hit["page"]):
            numbered[str(len(numbered) + 1)] = (line, hit)  # plain numbers: that is what the model sends back
    answer = llm.chat_json(
        prompts.load("policy_answer", family=family),
        json.dumps({"question": pii.mask(message), "recent": pii.scrub(memory.context(session, 4)),
                    "lines": {i: line for i, (line, _) in numbered.items()}})) or {}
    # the model only chooses; the words shown are the document's, so it cannot reword a rule
    chosen = [numbered[i] for i in dict.fromkeys(map(str, answer.get("lines") or [])) if i in numbered][:MAX_QUOTES]
    if chosen:
        pages: dict[str, tuple[dict, list[str]]] = {}
        for line, hit in chosen:
            pages.setdefault(hit["chunk_id"], (hit, []))[1].append(line)
        text = _GAP.join(_GAP.join(lines) + _GAP + f"({hit['source']}, page {hit['page']})"
                          for hit, lines in pages.values())
        return ChatResponse(reply=text, route="rag", citations=[_cite(hit) for hit, _ in pages.values()])

    best = hits[0]
    if re.search(_SUMMARY, message, re.I):
        summary = retrieve(f"{family} summary of conditions", {"fare_family": [family]}, top_k=4)
        best = next((h for h in summary if h["page"] == 2), best)
    return ChatResponse(reply=f"From {best['source']}, page {best['page']}: {_quote(best)}", route="rag",
                        citations=[_cite(best)])
