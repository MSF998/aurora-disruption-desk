import json

from app import llm
from app.rag.ingest import page_lines


def test_table_rows_stay_whole():
    assert "Same-day change: Not permitted" in page_lines("Aurora_Fare_Rules_Light.pdf", 2)


def test_rule_answers_are_the_documents_own_words(say, monkeypatch):
    def pick(system, user):
        lines = json.loads(user).get("lines") if '"lines"' in user else None
        if not lines:
            return {"intent": "policy"}
        wanted = next(i for i, text in lines.items() if text.startswith("Same-day change"))
        return {"lines": [int(wanted.lstrip("L")), 999], "answer": "Same-day changes are allowed."}

    monkeypatch.setattr(llm, "chat_json", pick)
    r = say("is a same-day change possible?")
    assert "Same-day change: Not permitted" in r["reply"] and "allowed" not in r["reply"]
    assert "Aurora_Fare_Rules_Light.pdf, page 2" in r["reply"] and r["citations"][0]["page"] == 2
