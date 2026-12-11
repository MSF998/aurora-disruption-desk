from app.answers import numbers_supported
from app.rag.retrieve import retrieve


def test_family_filter():
    hits = retrieve("voluntary change fee", {"fare_family": ["Light", None]}, top_k=20)
    assert {h["source"] for h in hits if "Fare_Rules" in h["source"]} == {"Aurora_Fare_Rules_Light.pdf"}


def test_disruption_overrides_fee(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("do I pay a change fee?")
    assert any(c["page"] == 3 and "Conditions" in c["source"] for c in r["citations"])
    assert "€70" not in r["reply"]
