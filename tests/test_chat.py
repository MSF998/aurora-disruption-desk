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


def test_own_hold_is_reused_when_plan_changes(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("Me and Ananya on AU209, Rohan on AU211")
    r = say("yes, but put Rohan on AU213")
    assert r["pending_action"]["args"]["assignments"] == {"P1": "AU209", "P3": "AU209", "P2": "AU213"}
    assert [c["args"]["flight_no"] for c in r["tool_calls"] if c["name"] == "hold_seats"] == ["AU213"]
    assert say("yes")["state"]["rebooking"]["stage"] == "done"


def test_partial_hold_is_reused_after_a_failure(say, cancel):
    from mock_api import server
    cancel("AU207", "2026-12-10", "TECH")
    server.store.patch_flight("AU211", "2026-12-10", {"seats_available": 0})
    assert say("Me and Ananya on AU209, Rohan on AU211")["state"]["rebooking"]["stage"] == "failed"
    r = say("Me and Ananya on AU209, Rohan on AU213")
    assert r["state"]["rebooking"]["stage"] == "confirm"


@pytest.mark.parametrize("message", ["Yes, rebook us", "yes please rebook", "Sure, go ahead", "Yes, that works"])
def test_natural_confirmations_book_the_held_plan(say, cancel, message):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    assert say(message)["state"]["rebooking"]["stage"] == "done"


@pytest.mark.parametrize("message", ["OK", "rebook us"])
def test_unclear_reply_keeps_and_reshows_the_plan(say, cancel, message):
    cancel("AU207", "2026-12-10", "TECH")
    held = say("move us all to AU211")["pending_action"]
    r = say(message)
    assert r["pending_action"] == held and "reply yes" in r["reply"].lower() and "AU211" in r["reply"]


def test_change_request_never_leaves_the_old_plan_pending(say, cancel, monkeypatch):
    from app import llm
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "alternatives"})
    r = say("yes, but put Rohan on the later one")
    assert r["pending_action"] is None and "rebook" not in names(say("yes"))


def test_amount_is_provisional_until_the_flight_lands(say):
    reply = say("what compensation do we get?", ref="W2PZ5K")["reply"]
    assert "planned arrival" not in reply  # nothing payable, nothing to revise
    assert "planned arrival" not in say("what compensation do I get?", ref="R4TL8N")["reply"]


def test_amount_for_an_unflown_rerouting_is_marked_provisional(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    say("yes")
    assert "planned arrival" in say("what compensation do we get?")["reply"]
