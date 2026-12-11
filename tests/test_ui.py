import httpx
from streamlit.testing.v1 import AppTest

REPLY = {"reply": "AU207 is delayed.", "route": "tool", "citations": [], "pending_action": {"name": "rebook", "args": {}},
         "tool_calls": [{"name": "get_flight_status", "args": {}, "result": {}, "status": "ok"}], "state": {}}


def fake(sent):
    def post(url, json=None, **kw):
        sent.append((url, json))
        return httpx.Response(200, json=REPLY, request=httpx.Request("POST", url))
    return post


def test_message_goes_to_chat_with_booking_context(monkeypatch):
    sent = []
    monkeypatch.setattr(httpx, "post", fake(sent))
    at = AppTest.from_file("../ui/streamlit_app.py", default_timeout=30).run()
    at.chat_input[0].set_value("any update?").run()
    url, body = sent[-1]
    assert url.endswith("/chat") and body["message"] == "any update?" and body["context"] == {"booking_ref": "K7QX2M"}
    assert any("AU207 is delayed." in m.value for m in at.markdown)
    assert not at.exception


def test_cancel_button_calls_the_mock_admin_route(monkeypatch):
    sent = []
    monkeypatch.setattr(httpx, "post", fake(sent))
    at = AppTest.from_file("../ui/streamlit_app.py", default_timeout=30).run()
    at.button(key="cancel").click().run()
    url, body = sent[-1]
    assert url.endswith("/admin/flights/AU207/2026-12-10") and body["status"] == "cancelled"
