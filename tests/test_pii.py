import json

from app import llm

SECRETS = ("Priya", "Rohan", "Ananya", "Nair", "K7QX2M", "priya@example.com")


def leaked(text):
    return [s for s in SECRETS if s.lower() in text.lower()]


def test_model_logs_and_sessions_get_no_personal_data(say, monkeypatch, tmp_path):
    prompts = []
    monkeypatch.setattr(llm, "chat_json", lambda system, user: prompts.append(user) or None)
    say("I'm Priya Nair (priya@example.com). Put Rohan and Ananya on AU211 for booking K7QX2M")
    say("How many checked bags can Ananya bring?")
    assert prompts and not leaked(" ".join(prompts)) and '"age"' not in " ".join(prompts)
    assert not leaked((tmp_path / "default-events.jsonl").read_text(encoding="utf-8"))
    saved = json.loads(next((tmp_path / "sessions").glob("*.json")).read_text(encoding="utf-8"))
    assert not leaked(json.dumps(saved["history"]))


def test_passenger_still_sees_real_names(say, cancel, monkeypatch):
    cancel("AU207", "2026-12-10", "TECH")
    assert "Rohan Nair" in say("Me and Ananya on AU209, Rohan on AU211")["reply"]
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "policy", "answer": "P2 may bring no checked bag.",
                                                       "sources": ["Aurora_Fare_Rules_Light.pdf#p2"]})
    assert say("what about bags for Rohan?")["reply"] == "Rohan Nair may bring no checked bag."
