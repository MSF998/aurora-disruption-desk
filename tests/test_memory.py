from app import llm, main, memory


def test_long_chats_are_summarised_and_prompts_stay_bounded(say, monkeypatch):
    prompts = []
    monkeypatch.setattr(llm, "chat_json", lambda system, user: prompts.append(user) or None)
    for i in range(20):
        say(f"hello number {i} " + "x" * 5000)
    session = next(iter(main.agent.sessions.values()))
    assert len(session["history"]) <= memory.MAX_MESSAGES and 0 < len(session["summary"]) <= memory.SUMMARY_CHARS
    assert max(map(len, prompts)) < 12000
