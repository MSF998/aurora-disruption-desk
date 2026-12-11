import json

import httpx
import pytest

from app import analytics, llm


@pytest.fixture
def events(tmp_path, monkeypatch):
    path = tmp_path / "events.jsonl"
    monkeypatch.setenv("ANALYTICS_PATH", str(path))
    return lambda: [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_every_turn_is_recorded_in_full(events, say):
    reply = say("status of AU207?")["reply"]
    e = events()[-1]
    assert e["type"] == "turn" and e["booking_ref"] == "K7QX2M" and e["message"] == "status of AU207?"
    assert (e["reply"], e["route"], e["intent"], e["error"]) == (reply, "tool", "status", None)
    assert [c["name"] for c in e["tool_calls"]] == ["get_booking", "get_flight_status"]
    assert e["tool_calls"][0]["result"]["body"]["passengers"][2]["name"] == "Ananya Nair"  # not truncated
    for key in ("ts", "session_id", "latency_ms", "citations", "pending_action", "state", "model_calls"):
        assert key in e


def test_failures_are_recorded(events, say, monkeypatch):
    from app.tools import airline_api
    monkeypatch.setattr(airline_api, "_client", lambda ref=None: httpx.Client(base_url="http://127.0.0.1:1"))
    say("status of AU207?")
    assert events()[-1]["error"].startswith("ConnectError")


def test_model_calls_are_recorded_without_the_key(events, say, monkeypatch):
    monkeypatch.undo()  # use the real client with a fake transport
    monkeypatch.setenv("ANALYTICS_PATH", str(events_path := analytics.path()))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-secret-value")
    answer = {"choices": [{"message": {"content": '{"intent": "smalltalk"}'}}], "usage": {"total_tokens": 42}}
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(200, json=answer, request=httpx.Request("POST", url)))
    analytics.start_turn()
    assert llm.chat_json("system text", "user text") == {"intent": "smalltalk"}
    call = analytics.model_calls()[0]
    assert (call["system"], call["user"], call["ok"], call["usage"]) == ("system text", "user text", True, {"total_tokens": 42})
    assert "sk-secret-value" not in json.dumps(call)


def test_logging_failure_never_breaks_the_chat(say, monkeypatch, tmp_path):
    monkeypatch.setenv("ANALYTICS_PATH", str(tmp_path))  # a directory: cannot be opened for writing
    assert "AU207" in say("status of AU207?")["reply"]
