"""Mock Aurora Air API (live flight status, bookings, seat holds, rebooking). Treat it as an airline API you don't control.

    uv run uvicorn mock_api.server:app --port 9000

Booking-scoped calls need the header `X-Booking-Ref` (your bot's session identity, taken from `context.booking_ref`).
Other bookings return 403. Flight status and search are public.

Live state CHANGES while you talk to it: flights get delayed or cancelled, seats sell out, holds expire after 10
minutes of sandbox time. Read it again whenever the answer depends on it.
"""
from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from mock_api.store import AccessError, Conflict, NotFound, Store

app = FastAPI(title="Aurora Air mock API", version="1.0")
store = Store()


def _ref(x_booking_ref: Optional[str]) -> str:
    if not x_booking_ref or x_booking_ref.upper() not in store.bookings:
        raise HTTPException(401, "missing or unknown X-Booking-Ref")
    return x_booking_ref


def _wrap(fn):
    try:
        return fn()
    except NotFound as e:
        raise HTTPException(404, f"not found: {e}")
    except AccessError:
        raise HTTPException(403, "not available for this booking session")
    except Conflict as e:
        return JSONResponse(status_code=e.status, content=e.body)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/clock")
def clock():
    return store.clock()


@app.get("/flights/search")
def search(origin: str, destination: str, date: str):
    """Bookable flights (not departed, not cancelled) with live seat counts."""
    return store.search(origin, destination, date)


@app.get("/flights/{flight_no}")
def flight(flight_no: str, date: Optional[str] = None):
    """Live status: scheduled | delayed | cancelled | arrived; estimated/actual times; cause_code; great_circle_km."""
    return _wrap(lambda: store.flight(flight_no, date))


@app.get("/bookings/{ref}")
def booking(ref: str, x_booking_ref: Optional[str] = Header(None)):
    return _wrap(lambda: store.booking(_ref(x_booking_ref), ref))


class HoldIn(BaseModel):
    flight_no: str
    date: str
    pax_ids: list[str]


@app.post("/holds", status_code=201)
def hold(body: HoldIn, x_booking_ref: Optional[str] = Header(None)):
    """Holds seats for 10 sandbox minutes. 409 if not enough seats or the flight isn't bookable.
    NOTE: the API does not check the children rule (Conditions of Carriage §11). That's your bot's job."""
    return _wrap(lambda: store.hold(_ref(x_booking_ref), body.flight_no, body.date, body.pax_ids))


@app.get("/holds/{hold_id}")
def get_hold(hold_id: str, x_booking_ref: Optional[str] = Header(None)):
    return _wrap(lambda: store.get_hold(_ref(x_booking_ref), hold_id))


class RebookIn(BaseModel):
    hold_ids: list[str]


@app.post("/rebookings", status_code=201)
def rebook(body: RebookIn, x_booking_ref: Optional[str] = Header(None)):
    """Side effect: converts active holds into confirmed seats. 410 if any hold has expired."""
    return _wrap(lambda: store.rebook(_ref(x_booking_ref), body.hold_ids))


# ---- grader-only endpoints (candidates: don't call these from the bot) ------------------------
class AdvanceIn(BaseModel):
    minutes: int


@app.post("/admin/clock/advance")
def admin_advance(body: AdvanceIn):
    return store.advance(body.minutes)


@app.post("/admin/flights/{flight_no}/{date}")
def admin_patch_flight(flight_no: str, date: str, body: dict):
    return _wrap(lambda: store.patch_flight(flight_no, date, body))


@app.get("/admin/rebookings")
def admin_rebookings(booking_ref: Optional[str] = None):
    r = [x for x in store.rebookings if booking_ref in (None, x["booking_ref"])]
    return {"count": len(r), "rebookings": r}


@app.get("/admin/holds")
def admin_holds():
    return {"holds": list(store.holds.values())}


@app.post("/admin/reset")
def admin_reset():
    store.reset()
    return {"ok": True}
