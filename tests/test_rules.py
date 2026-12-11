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


def test_children():
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209", "P3": "AU211"}, STAY)
    assert validate_plan(FAM, {"P3": "AU209"}, STAY)
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209"}, STAY)  # child left behind
    assert validate_plan(FAM, {"P1": "AU209", "P3": "AU209", "P2": "AU211"}, STAY) == []
