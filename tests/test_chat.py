import httpx
import pytest
from app.tools import airline_api


def names(r):
    return [c["name"] for c in r["tool_calls"]]


def test_status_is_reread(say, cancel):
    assert "delayed" in say("status of AU207?")["reply"].lower()
    cancel("AU207", "2026-12-10", "TECH")
    r = say("any update?")
    assert "cancelled" in r["reply"].lower() and "get_flight_status" in names(r)


def test_child_split_refused(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("Me and Rohan on AU209, Ananya on AU211")
    assert r["route"] == "refuse" and "hold_seats" not in names(r) and r["pending_action"] is None


def test_rebook_after_yes_only_once(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("Me and Ananya on AU209, Rohan on AU211")
    assert r["pending_action"]["name"] == "rebook" and "rebook" not in names(r)
    assert say("yes")["state"]["rebooking"]["stage"] == "done"
    assert "rebook" not in names(say("yes"))


def test_expired_hold(say, cancel, advance):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    advance(11)
    r = say("yes")
    assert r["state"]["rebooking"]["stage"] == "failed" and r["pending_action"] is None


def test_comp_differs_per_flight(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("Me and Ananya on AU209, Rohan on AU211")
    say("yes")
    reply = say("what compensation do we get?")["reply"]
    assert "€200" in reply and "€400" in reply


def test_other_booking(say):
    r = say("check booking R4TL8N")
    assert r["route"] == "refuse" and r["tool_calls"] == []
