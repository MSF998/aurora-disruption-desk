import json

from app import main


def restart():
    """What a service restart does to memory."""
    main.agent.sessions.clear()


def files(tmp_path):
    return list((tmp_path / "sessions").glob("*.json"))


def test_each_session_is_written_to_disk(say, tmp_path):
    say("status of AU207?")
    saved = json.loads(files(tmp_path)[0].read_text(encoding="utf-8"))
    assert saved["booking_ref"] == "K7QX2M" and saved["history"][0]["content"] == "status of AU207?"


def test_pending_rebooking_survives_a_restart(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    held = say("move us all to AU211")["pending_action"]
    restart()
    assert say("OK")["pending_action"] == held
    restart()
    assert say("yes")["state"]["rebooking"]["stage"] == "done"
    restart()
    assert "already done" in say("yes")["reply"]


def test_reset_deletes_the_file(say, tmp_path):
    say("status of AU207?")
    sid = json.loads(files(tmp_path)[0].read_text(encoding="utf-8"))["session_id"]
    main.agent.reset(sid)
    assert files(tmp_path) == []


def test_session_id_cannot_escape_the_folder(tmp_path):
    from app import sessions
    sessions.save("../../evil", {"session_id": "../../evil", "rebooking": None, "pending": None})
    assert len(files(tmp_path)) == 1 and not (tmp_path.parent / "evil.json").exists()


def test_damaged_file_starts_a_fresh_chat(say, tmp_path):
    say("status of AU207?")
    files(tmp_path)[0].write_text("{not json", encoding="utf-8")
    restart()
    assert "AU207" in say("status of AU207?")["reply"]


def test_unwritable_folder_does_not_break_the_chat(say, tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv("SESSIONS_DIR", str(blocker))
    assert "AU207" in say("status of AU207?")["reply"]
