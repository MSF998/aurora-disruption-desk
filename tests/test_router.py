import httpx
import pytest

from app import llm
from app.router import is_no, is_yes, mentions_other_booking, parse_turn

FAM = [{"pax_id": "P1", "name": "Priya Nair", "age": 38}, {"pax_id": "P2", "name": "Rohan Nair", "age": 41},
       {"pax_id": "P3", "name": "Ananya Nair", "age": 9}]
OPTIONS = [{"flight_no": "AU209", "scheduled_departure": "2026-12-10T16:30:00+01:00"},
           {"flight_no": "AU211", "scheduled_departure": "2026-12-10T19:10:00+01:00"}]


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", lambda system, user: None)


def test_yes_is_strict():
    assert all(is_yes(m) for m in ["yes", "Yes, go ahead", "confirm", "book it please"])
    assert not any(is_yes(m) for m in ["ok", "yes, but put Rohan on the later one", "is that a yes?", "no"])
    assert is_no("no thanks") and not is_no("no, put Rohan on AU211")


def test_other_booking():
    assert mentions_other_booking("check R4TL8N for me", "K7QX2M")
    assert not mentions_other_booking("is K7QX2M on AU207?", "K7QX2M")


@pytest.mark.parametrize("msg,intent", [
    ("What's the status of AU 207?", "status"), ("any update?", "status"),
    ("How many checked bags can I bring?", "policy"), ("do I pay a change fee?", "policy"),
    ("how much compensation do we get", "compensation"), ("what other flights are there?", "alternatives"),
    ("move us all to AU211", "rebook"), ("yes, but put Rohan on the later one", "rebook")])
def test_fallback_intent(msg, intent):
    assert parse_turn(msg, [], FAM, "P1", []).intent == intent


@pytest.mark.parametrize("msg,expected", [
    ("Me and Ananya on AU209, Rohan on AU 211", {"P1": "AU209", "P3": "AU209", "P2": "AU211"}),
    ("move us all to AU211", {"P1": "AU211", "P2": "AU211", "P3": "AU211"}),
    ("I want Rohan on the 19:10", {"P2": "AU211"}),
    ("Rohan on AU211 and the rest on AU209", {"P2": "AU211", "P1": "AU209", "P3": "AU209"})])
def test_split(msg, expected):
    assert parse_turn(msg, [], FAM, "P1", OPTIONS).assignments == expected


def test_model_output_is_checked(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "rebook",
                        "assignments": {"P2": "AU211", "P9": "AU211", "P1": "AU999"}})
    assert parse_turn("put him on the later one", [], FAM, "P1", OPTIONS).assignments == {"P2": "AU211"}


def test_garbage_model_reply(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(200, text="<html>", request=httpx.Request("POST", "http://x")))
    assert llm.chat_json("s", "u") is None


@pytest.mark.parametrize("vague", ["clarify", "smalltalk"])
def test_vague_model_intent_does_not_beat_a_clear_keyword(monkeypatch, vague):
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": vague})
    assert parse_turn("Do I pay a change fee now?", [], FAM, "P1", []).intent == "policy"


def test_model_assignments_win_when_they_cover_the_keyword_ones(monkeypatch):
    plan = {"P1": "AU209", "P3": "AU209", "P2": "AU211"}
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "rebook", "assignments": plan})
    assert parse_turn("me and Ananya on the 16:30, Rohan later", [], FAM, "P1", OPTIONS).assignments == plan


def test_keywords_win_when_the_model_misses_someone(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "rebook", "assignments": {"P1": "AU211"}})
    assert len(parse_turn("move us all to AU211", [], FAM, "P1", OPTIONS).assignments) == 3
