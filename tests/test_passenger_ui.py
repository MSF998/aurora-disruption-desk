import httpx
from streamlit.testing.v1 import AppTest

REPLY = {"reply": "AU207 is delayed.", "route": "tool", "citations": [], "tool_calls": [{"name": "get_flight_status"}],
         "pending_action": {"name": "rebook", "args": {}}, "state": {}}


def test_passenger_sees_only_the_conversation(monkeypatch):
    sent = []

    def post(url, json=None, **kw):
        sent.append(json)
        return httpx.Response(200, json=REPLY, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    at = AppTest.from_file("../ui/passenger_app.py", default_timeout=30).run()
    at.chat_input[0].set_value("any update?").run()
    assert sent[-1]["context"] == {"booking_ref": "K7QX2M"} and not at.exception
    assert any("AU207 is delayed." in m.value for m in at.markdown)
    shown = " ".join(e.value for e in [*at.markdown, *at.caption])
    assert "get_flight_status" not in shown and "route" not in shown
    assert not at.sidebar.children and [b.label for b in at.button] == ["Yes, rebook", "No"]
