"""One JSON file per chat session, so conversations survive a restart.

Folder: sessions/ (set SESSIONS_DIR to move it). The files hold passenger names and messages, so the folder is
git-ignored. A disk problem never breaks a chat: the in-memory copy keeps working.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import asdict
from pathlib import Path

from app import pii
from app.contract import PendingAction
from app.workflows.rebooking import RebookingDraft

log = logging.getLogger(__name__)
DEFAULT_DIR = Path(__file__).resolve().parents[1] / "sessions"


def _file(session_id: str) -> Path:
    # hashed: the session id is caller-supplied and must not choose the path
    return Path(os.getenv("SESSIONS_DIR") or DEFAULT_DIR) / (hashlib.sha256(session_id.encode()).hexdigest() + ".json")


def save(session_id: str, session: dict) -> None:
    draft, pending = session["rebooking"], session["pending"]
    data = {**session, "session_id": session_id, "history": pii.scrub(session.get("history", [])), "rebooking": asdict(draft) if draft else None,
            "pending": pending.model_dump() if pending else None}
    try:
        target = _file(session_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        part.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
        os.replace(part, target)  # never leaves a half-written session behind
    except OSError as e:
        log.warning("session not saved: %s", type(e).__name__)


def load(session_id: str) -> dict | None:
    try:
        data = json.loads(_file(session_id).read_text(encoding="utf-8"))
        data["rebooking"] = RebookingDraft(**data["rebooking"]) if data["rebooking"] else None
        data["pending"] = PendingAction(**data["pending"]) if data["pending"] else None
        return data
    except FileNotFoundError:
        return None
    except Exception as e:  # noqa: BLE001 - a damaged file means a fresh chat
        log.warning("session not loaded: %s", type(e).__name__)
        return None


def delete(session_id: str) -> None:
    try:
        _file(session_id).unlink(missing_ok=True)
    except OSError as e:
        log.warning("session not deleted: %s", type(e).__name__)
