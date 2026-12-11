from app.answers import numbers_supported
from app.rag.retrieve import retrieve


def test_family_filter():
    hits = retrieve("voluntary change fee", {"fare_family": ["Light", None]}, top_k=20)
    assert {h["source"] for h in hits if "Fare_Rules" in h["source"]} == {"Aurora_Fare_Rules_Light.pdf"}


def test_unsupported_number():
    assert not numbers_supported("The fee is €40.", ["Fee: €70 per passenger"])
    assert numbers_supported("The fee is €70.", ["Fee: €70 per passenger"])


def test_bag_answer_without_model(say):
    r = say("How many checked bags can I bring?", ref="W2PZ5K")
    assert {"source": "Aurora_Fare_Rules_Flex.pdf", "page": 2}.items() <= r["citations"][0].items()
    assert "2 checked bags" in r["reply"]
    assert [c for c in r["tool_calls"] if c["name"] == "retrieve"][0]["args"]["filters"] == {"fare_family": ["Flex", None]}


def test_disruption_overrides_fee(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("do I pay a change fee?")
    assert any(c["page"] == 3 and "Conditions" in c["source"] for c in r["citations"])
    assert "€70" not in r["reply"]


def test_model_number_not_in_documents_is_dropped(say, monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "chat_json", lambda s, u: {"intent": "policy", "answer": "You get 5 bags.", "sources": []})
    assert "5 bags" not in say("How many checked bags can I bring?")["reply"]
