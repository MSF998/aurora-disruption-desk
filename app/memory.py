"""Keeps a conversation small: recent messages verbatim, everything older folded into a short summary."""
from __future__ import annotations

import json

from app import llm, pii

MAX_MESSAGES = 12     # fold the older ones once history grows past this
KEEP_RECENT = 6
MESSAGE_CHARS = 1500  # one pasted wall of text must not fill the context
SUMMARY_CHARS = 800

_PROMPT = ('Update the running summary of an airline chat. Keep what the passenger wants, preferences and open '
           'questions. Leave out flight status, seat counts and money amounts: they change and are looked up again. '
           'Reply with JSON only: {"summary": string}.')


def add(session: dict, message: str, reply: str) -> None:
    session["history"] += [{"role": "user", "content": message[:MESSAGE_CHARS]},
                           {"role": "assistant", "content": reply[:MESSAGE_CHARS]}]
    if len(session["history"]) <= MAX_MESSAGES:
        return
    older, session["history"] = session["history"][:-KEEP_RECENT], session["history"][-KEEP_RECENT:]
    previous = session.get("summary", "")
    out = llm.chat_json(_PROMPT, json.dumps({"summary": previous, "messages": pii.scrub(older)})) or {}
    summary = out.get("summary")
    if not isinstance(summary, str) or not summary.strip():  # no model: keep the passenger's own words
        summary = " | ".join(filter(None, [previous] + [m["content"][:100] for m in older if m["role"] == "user"]))
    session["summary"] = pii.mask(summary)[-SUMMARY_CHARS:]


def context(session: dict, last: int) -> list[dict]:
    summary = session.get("summary")
    return ([{"role": "summary", "content": summary}] if summary else []) + session["history"][-last:]
