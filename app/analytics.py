"""Append-only record of everything the service does, one JSON object per line, for later analysis.

Default file: logs/events.jsonl (set ANALYTICS_PATH to move it). It holds passenger names and messages,
so it is git-ignored. API keys are never written. A logging failure never breaks a chat.
"""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import logging
import os
from pathlib import Path

from app import pii

log = logging.getLogger(__name__)
DEFAULT_PATH = Path(__file__).resolve().parents[1] / "logs" / "events.jsonl"

_turn: contextvars.ContextVar[dict | None] = contextvars.ContextVar("analytics_turn", default=None)


def path() -> Path:
    return Path(os.getenv("ANALYTICS_PATH") or DEFAULT_PATH)


def start_turn() -> dict:
    turn = {"intent": None, "error": None, "tool_calls": [], "model_calls": []}
    _turn.set(turn)
    return turn


def note(key: str, value) -> None:
    if (turn := _turn.get()) is not None:
        turn[key] = value


def add(key: str, value) -> None:
    if (turn := _turn.get()) is not None:
        turn[key].append(value)


def model_calls() -> list[dict]:
    turn = _turn.get()
    return turn["model_calls"] if turn else []


def record(kind: str, **fields) -> None:
    event = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(), "type": kind, **pii.scrub(fields)}
    try:
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, default=str, ensure_ascii=False) + "\n")
    except Exception as e:  # noqa: BLE001
        log.warning("analytics write failed: %s", type(e).__name__)
