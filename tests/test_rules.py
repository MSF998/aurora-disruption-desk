import pytest

from app.disruption import current_segments, disrupted_segments, is_disrupted
from app.workflows.rebooking import validate_plan

FAM = [{"pax_id": "P1", "name": "Priya Nair", "age": 38}, {"pax_id": "P2", "name": "Rohan Nair", "age": 41},
       {"pax_id": "P3", "name": "Ananya Nair", "age": 9}]
STAY = {p["pax_id"]: "AU207" for p in FAM}


def flight(est, status="delayed"):
    return {"status": status, "scheduled_departure": "2026-12-10T14:05:00+01:00", "estimated_departure": est}


def test_disrupted_threshold():
    assert not is_disrupted(flight("2026-12-10T15:40:00+01:00"))
    assert is_disrupted(flight("2026-12-10T17:05:00+01:00"))
    assert is_disrupted(flight(None, "cancelled"))


def test_segments_after_rerouting():
    booking = {"segments": [
        {"flight_no": "AU305", "date": "2026-12-09", "pax_ids": ["P1"], "status": "cancelled"},
        {"flight_no": "AU309", "date": "2026-12-09", "pax_ids": ["P1"], "status": "flown", "rebooked_from": "AU305"}]}
    assert current_segments(booking)["P1"]["flight_no"] == "AU309"
    original, rerouting = disrupted_segments(booking)["P1"]
    assert (original["flight_no"], rerouting["flight_no"]) == ("AU305", "AU309")


def test_children():
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209", "P3": "AU211"}, STAY)
    assert validate_plan(FAM, {"P3": "AU209"}, STAY)
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209"}, STAY)  # child left behind
    assert validate_plan(FAM, {"P1": "AU209", "P3": "AU209", "P2": "AU211"}, STAY) == []


@pytest.mark.parametrize("child,adult,ok", [(11, 16, True), (11, 15, False), (12, 15, True)])
def test_ages(child, adult, ok):
    pax = [{"pax_id": "A", "name": "a", "age": adult}, {"pax_id": "C", "name": "c", "age": child}]
    assert (validate_plan(pax, {"C": "AU209", "A": "AU209"}) == []) is ok
    if child < 12:  # moved without the adult
        assert validate_plan(pax, {"C": "AU209"}, {"A": "AU207", "C": "AU207"})
