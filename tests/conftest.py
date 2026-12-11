import itertools

import pytest
from fastapi.testclient import TestClient

from app import llm, main
from app.tools import airline_api
from mock_api import server

_sessions = itertools.count()


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Fresh in-process mock API, no model."""
    monkeypatch.setenv("ANALYTICS_PATH", str(tmp_path / "default-events.jsonl"))
    monkeypatch.setenv("SESSIONS_DIR", str(tmp_path / "sessions"))
    server.store.reset()
    main.agent.sessions.clear()

    def client(booking_ref=None):
        return TestClient(server.app, headers={"X-Booking-Ref": booking_ref} if booking_ref else {})

    monkeypatch.setattr(airline_api, "_client", client)
    monkeypatch.setattr(llm, "chat_json", lambda system, user: None)


@pytest.fixture
def say():
    client, sid = TestClient(main.app), f"t{next(_sessions)}"

    def _say(message, ref="K7QX2M"):
        r = client.post("/chat", json={"session_id": sid, "message": message, "context": {"booking_ref": ref}})
        assert r.status_code == 200
        return r.json()

    return _say


@pytest.fixture
def cancel():
    return lambda flight, date, cause: server.store.patch_flight(flight, date, {"status": "cancelled", "cause_code": cause})


@pytest.fixture
def advance():
    return server.store.advance
