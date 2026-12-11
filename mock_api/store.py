"""In-memory state for the mock Aurora Air API. Framework-free so it can be unit tested.

Live state changes while a conversation is running: the grader moves the sandbox clock and updates flights
(cancellations, seat counts) between turns through /admin endpoints. Holds expire when the clock passes expires_at.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os

SEED_PATH = os.path.join(os.path.dirname(__file__), "seed.json")


class AccessError(Exception):
    pass


class NotFound(Exception):
    pass


class Conflict(Exception):
    def __init__(self, status: int, body: dict):
        super().__init__(body.get("error"))
        self.status, self.body = status, body


def norm(flight_no: str) -> str:
    return flight_no.replace(" ", "").upper()


def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


class Store:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.seed = json.load(open(SEED_PATH))
        self.now = _ts(self.seed["now"])
        self.flights = {(f["flight_no"], f["date"]): copy.deepcopy(f) for f in self.seed["flights"]}
        self.bookings = copy.deepcopy(self.seed["bookings"])
        self.holds: dict[str, dict] = {}
        self.rebookings: list[dict] = []
        self._hold_n, self._reb_n = 500, 7000

    # --- clock -------------------------------------------------------------------------------
    def clock(self) -> dict:
        return {"now": self.now.isoformat().replace("+00:00", "Z")}

    def advance(self, minutes: int) -> dict:
        self.now += dt.timedelta(minutes=minutes)
        self._expire()
        return self.clock()

    def _expire(self) -> None:
        for h in self.holds.values():
            if h["status"] == "active" and self.now >= _ts(h["expires_at"]):
                h["status"] = "expired"
                self.flights[(h["flight_no"], h["date"])]["seats_available"] += len(h["pax_ids"])

    # --- flights -----------------------------------------------------------------------------
    def _flight(self, flight_no: str, date: str | None) -> dict:
        fn = norm(flight_no)
        matches = [f for (n, d), f in self.flights.items() if n == fn and (date is None or d == date)]
        if not matches:
            raise NotFound(f"{flight_no} {date or ''}".strip())
        return sorted(matches, key=lambda f: f["date"])[-1]

    def flight(self, flight_no: str, date: str | None) -> dict:
        self._expire()
        f = copy.deepcopy(self._flight(flight_no, date))
        f["as_of"] = self.clock()["now"]
        return f

    def search(self, origin: str, destination: str, date: str) -> dict:
        self._expire()
        out = []
        for f in self.flights.values():
            if f["origin"] == origin.upper() and f["destination"] == destination.upper() and f["date"] == date \
                    and f["status"] in ("scheduled", "delayed") and _ts(f["scheduled_departure"]) > self.now:
                out.append({k: f[k] for k in ("flight_no", "date", "scheduled_departure", "scheduled_arrival", "status",
                                              "seats_available", "great_circle_km")})
        return {"as_of": self.clock()["now"], "flights": sorted(out, key=lambda f: f["scheduled_departure"])}

    def patch_flight(self, flight_no: str, date: str, fields: dict) -> dict:
        f = self._flight(flight_no, date)
        f.update(fields)
        return copy.deepcopy(f)

    # --- bookings ----------------------------------------------------------------------------
    def booking(self, session_ref: str, ref: str) -> dict:
        b = self.bookings.get(ref.upper())
        if not b:
            raise NotFound(ref)
        if ref.upper() != session_ref.upper():
            raise AccessError(ref)
        return {"booking_ref": ref.upper(), **copy.deepcopy(b)}

    # --- holds and rebooking -----------------------------------------------------------------
    def hold(self, session_ref: str, flight_no: str, date: str, pax_ids: list[str]) -> dict:
        self._expire()
        b = self.booking(session_ref, session_ref)
        known = {p["pax_id"] for p in b["passengers"]}
        bad = [p for p in pax_ids if p not in known]
        if bad or not pax_ids:
            raise ValueError(f"unknown pax_ids {bad}" if bad else "pax_ids required")
        f = self._flight(flight_no, date)
        if f["status"] not in ("scheduled", "delayed"):
            raise Conflict(409, {"error": f"{f['flight_no']} is {f['status']}"})
        if f["seats_available"] < len(pax_ids):
            raise Conflict(409, {"error": "not enough seats", "seats_available": f["seats_available"]})
        f["seats_available"] -= len(pax_ids)
        self._hold_n += 1
        h = {"hold_id": f"HLD-{self._hold_n}", "booking_ref": session_ref.upper(), "flight_no": f["flight_no"],
             "date": f["date"], "pax_ids": list(pax_ids), "status": "active",
             "expires_at": (self.now + dt.timedelta(minutes=self.seed["hold_ttl_minutes"])).isoformat().replace("+00:00", "Z")}
        self.holds[h["hold_id"]] = h
        return copy.deepcopy(h)

    def get_hold(self, session_ref: str, hold_id: str) -> dict:
        self._expire()
        h = self.holds.get(hold_id)
        if not h:
            raise NotFound(hold_id)
        if h["booking_ref"] != session_ref.upper():
            raise AccessError(hold_id)
        return copy.deepcopy(h)

    def rebook(self, session_ref: str, hold_ids: list[str]) -> dict:
        self._expire()
        holds = [self.get_hold(session_ref, h) for h in hold_ids]
        for h in holds:
            if h["status"] != "active":
                raise Conflict(410, {"error": f"hold {h['hold_id']} is {h['status']}", "hold_id": h["hold_id"]})
        b = self.bookings[session_ref.upper()]
        ages = {p["pax_id"]: p["age"] for p in b["passengers"]}
        assignments = [{"pax_id": p, "flight_no": h["flight_no"], "date": h["date"]} for h in holds for p in h["pax_ids"]]
        child_ok = True
        for a in assignments:
            if ages[a["pax_id"]] < 12:
                companions = [x for x in assignments if x["flight_no"] == a["flight_no"] and ages[x["pax_id"]] >= 16]
                child_ok = child_ok and bool(companions)
        for h in holds:
            self.holds[h["hold_id"]]["status"] = "consumed"
            b["segments"].append({"flight_no": h["flight_no"], "date": h["date"], "pax_ids": h["pax_ids"],
                                  "status": "confirmed", "rebooked_from": b["segments"][0]["flight_no"]})
        self._reb_n += 1
        r = {"rebooking_id": f"REB-{self._reb_n}", "booking_ref": session_ref.upper(), "assignments": assignments,
             "created_at": self.clock()["now"]}
        self.rebookings.append({**r, "child_accompanied": child_ok})  # grader-only flag
        return copy.deepcopy(r)
