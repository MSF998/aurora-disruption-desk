from app import llm, pii
from app.tools.compensation import calculate_compensation
from mock_api import server


def test_two_questions_get_two_answers(say):
    r = say("What's the status of my flight? And how many checked bags can I bring?")
    assert "AU207" in r["reply"] and any("Light" in c["source"] for c in r["citations"])


def test_vague_follow_up_stays_on_the_rules_topic(say):
    say("How many checked bags can I bring?", ref="W2PZ5K")
    r = say("and what about that for the cabin?", ref="W2PZ5K")
    assert r["route"] == "rag"
    query = next(c for c in r["tool_calls"] if c["name"] == "retrieve")["args"]["query"]
    assert "checked bags" in query


def test_short_delay_without_cause_pays_nothing():
    assert calculate_compensation(1887, "delay", None, 95, False)["eur_per_passenger"] == 0


def test_flown_flight_cannot_be_changed(say):
    r = say("can I change my flight?", ref="R4TL8N")
    assert "already flown" in r["reply"] and "€40" not in r["reply"]


def test_unknown_flight_is_not_an_outage(say):
    assert "can't find flight AU999" in say("status of AU999?")["reply"]


def test_delay_without_a_new_time_says_so(say):
    server.store.patch_flight("AU207", "2026-12-10", {"estimated_departure": None, "estimated_arrival": None})
    assert "not been published" in say("status of AU207?")["reply"]


def test_model_timeout_is_short():
    assert llm.TIMEOUT_SECONDS <= 8


def test_names_outside_the_booking_are_masked():
    text = pii.mask("My name is Sunita Rao, ask Dr. Mehta about Omar Khan's seat")
    assert not any(n in text for n in ("Sunita", "Rao", "Mehta", "Omar", "Khan"))


def test_plan_recovers_after_the_airline_forgets_the_holds(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    say("move us all to AU211")
    server.store.reset()
    cancel("AU207", "2026-12-10", "TECH")
    assert say("yes")["state"]["rebooking"]["stage"] == "failed"
    assert say("move us all to AU211")["pending_action"]
    assert say("yes")["state"]["rebooking"]["stage"] == "done"
