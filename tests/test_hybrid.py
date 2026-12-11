from app.rag.retrieve import bm25_rank, retrieve, rrf


def test_rrf_rewards_agreement_between_rankings():
    assert rrf([["a", "b", "c"], ["b", "c", "a"]])[0] == "b"
    assert rrf([["a", "b"], []]) == ["a", "b"]


def test_bm25_finds_exact_terms_and_ignores_pages_without_them():
    docs = {"p1": "Cancellation is refundable.", "p2": "Cause code BIRD: bird strike.", "p3": "Meals and hotels."}
    assert bm25_rank("what is code BIRD", docs) == ["p2"]
    assert bm25_rank("zebra", docs) == []


def test_exact_code_reaches_the_cause_table():
    top = retrieve("BIRD cause code", {"fare_family": ["Light", None]}, top_k=1)[0]
    assert (top["source"], top["page"]) == ("Aurora_Compensation_Policy_2026.pdf", 4)


def test_keyword_search_respects_the_fare_filter():
    hits = retrieve("extra legroom seat Flex", {"fare_family": ["Light", None]}, top_k=20)
    assert {h["source"] for h in hits if "Fare_Rules" in h["source"]} == {"Aurora_Fare_Rules_Light.pdf"}
