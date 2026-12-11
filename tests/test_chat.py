import httpx

from app.tools import airline_api


def names(r):
    return [c["name"] for c in r["tool_calls"]]


def test_status_is_reread(say, cancel):
    assert "delayed" in say("status of AU207?")["reply"].lower()
    cancel("AU207", "2026-12-10", "TECH")
    r = say("any update?")
    assert "cancelled" in r["reply"].lower() and "get_flight_status" in names(r)


def test_delay_under_3h_not_rebooked(say):
    r = say("move us all to AU211")
    assert "hold_seats" not in names(r) and "70" in r["reply"]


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


def test_changed_plan_replaces_pending(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    first = say("move us all to AU211")["pending_action"]
    r = say("yes, but put Rohan on AU209")
    assert "rebook" not in names(r) and r["pending_action"] != first
    assert r["pending_action"]["args"]["assignments"] == {"P1": "AU211", "P2": "AU209", "P3": "AU211"}


def test_sold_out_not_rebooked(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("move us all to AU209")
    assert r["pending_action"] is None and r["state"]["rebooking"]["stage"] == "failed"
    assert "2 seat" in r["reply"]


def test_target_cancelled_after_hold(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    cancel("AU211", "2026-12-10", "WX")
    r = say("yes")
    assert "rebook" not in names(r) and r["state"]["rebooking"]["stage"] == "failed"


def test_expired_hold(say, cancel, advance):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    advance(11)
    r = say("yes")
    assert r["state"]["rebooking"]["stage"] == "failed" and r["pending_action"] is None


def test_comp_crew_rerouted(say):
    r = say("what compensation do I get?", ref="R4TL8N")
    assert "€200" in r["reply"] and "calculate_compensation" in names(r)


def test_comp_weather(say):
    assert "€0" in say("what compensation do I get?", ref="W2PZ5K")["reply"]


def test_comp_differs_per_flight(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("Me and Ananya on AU209, Rohan on AU211")
    say("yes")
    reply = say("what compensation do we get?")["reply"]
    assert "€200" in reply and "€400" in reply


def test_other_booking(say):
    r = say("check booking R4TL8N")
    assert r["route"] == "refuse" and r["tool_calls"] == []


def test_api_down(say, monkeypatch):
    monkeypatch.setattr(airline_api, "_client", lambda ref=None: httpx.Client(base_url="http://127.0.0.1:1"))
    assert "couldn't check" in say("status of AU207?")["reply"].lower()
