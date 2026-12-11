"""Thin, traced clients for the mock airline API. booking_ref must come from request context, never from the user's text."""
from __future__ import annotations

import os

import httpx

from app.contract import traced_tool



def direct(url: str) -> str:
    """'localhost' tries IPv6 first on Windows and costs about 2 s per call."""
    return url.replace("//localhost:", "//127.0.0.1:")


BASE = direct(os.getenv("MOCK_API_URL", "http://127.0.0.1:9000"))
SSL_CONTEXT = httpx.create_ssl_context()  # built once: loading certificates on every call is slow


def _client(booking_ref: str | None = None) -> httpx.Client:
    return httpx.Client(base_url=BASE, headers={"X-Booking-Ref": booking_ref} if booking_ref else {}, timeout=10,
                        verify=SSL_CONTEXT)


def get_clock() -> dict:
    with _client() as c:
        return c.get("/clock").json()


@traced_tool("get_booking")
def get_booking(booking_ref: str) -> dict:
    with _client(booking_ref) as c:
        r = c.get(f"/bookings/{booking_ref}")
        return {"http_status": r.status_code, "body": r.json()}


@traced_tool("get_flight_status")
def get_flight_status(flight_no: str, date: str | None = None) -> dict:
    with _client() as c:
        r = c.get(f"/flights/{flight_no.replace(' ', '')}", params={"date": date} if date else None)
        return {"http_status": r.status_code, "body": r.json()}


@traced_tool("find_alternatives")
def find_alternatives(origin: str, destination: str, date: str) -> dict:
    with _client() as c:
        return c.get("/flights/search", params={"origin": origin, "destination": destination, "date": date}).json()


@traced_tool("hold_seats")
def hold_seats(booking_ref: str, flight_no: str, date: str, pax_ids: list[str]) -> dict:
    """409 = not enough seats / not bookable. Return structured results, don't raise."""
    with _client(booking_ref) as c:
        r = c.post("/holds", json={"flight_no": flight_no, "date": date, "pax_ids": pax_ids})
        return {"http_status": r.status_code, "body": r.json()}


@traced_tool("get_hold")
def get_hold(booking_ref: str, hold_id: str) -> dict:
    with _client(booking_ref) as c:
        r = c.get(f"/holds/{hold_id}")
        return {"http_status": r.status_code, "body": r.json()}


@traced_tool("rebook")
def rebook(booking_ref: str, hold_ids: list[str]) -> dict:
    """Side effect! Only after explicit confirmation (enforce in code). 410 = a hold expired."""
    with _client(booking_ref) as c:
        r = c.post("/rebookings", json={"hold_ids": hold_ids})
        return {"http_status": r.status_code, "body": r.json()}
