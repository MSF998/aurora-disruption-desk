"""Masks personal data before it leaves the process (model calls) or is written to disk (logs, saved chats).

Names on a booking become pax ids, booking references a stable code, plus pattern rules for emails, phone and
document numbers. Only names the service has seen on a booking can be recognised.
"""
from __future__ import annotations

import hashlib
import re

_names: dict[str, str] = {}     # lower-case full or first name -> pax_id
_surnames: set[str] = set()
_full: dict[str, str] = {}      # pax_id -> full name, for the last booking remembered
_refs: set[str] = set()

_CAP = r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?"
# names that are not on a booking: only the ones introduced in a recognisable way
_PATTERNS = [(re.compile(r"(?i:(?<=my name is )|(?<=i am )|(?<=i'm )|(?<=named )|(?<=called )|(?<=colleague )|(?<=friend ))" + _CAP), "[NAME]"),
             (re.compile(r"\b(?:Mr|Mrs|Ms|Dr)\.?\s+" + _CAP), "[NAME]"),
             (re.compile(r"\b[A-Z][a-z]+\s+[A-Z][a-z]+(?='s\b)"), "[NAME]"),
             (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[EMAIL]"),
             (re.compile(r"\+\d[\d ()-]{7,}\d|\b\d{9,}\b"), "[NUMBER]"),
             (re.compile(r"\b[A-Z]{1,2}\d{6,9}\b"), "[DOCUMENT]")]


def remember(passengers: list[dict] = (), booking_ref: str | None = None) -> None:
    for p in passengers:
        full = p["name"].lower().split()
        _names[" ".join(full)] = _names[full[0]] = p["pax_id"]
        _surnames.update(full[1:])
    if booking_ref:
        _refs.add(str(booking_ref).upper())


def _word(text: str, word: str, replacement: str) -> str:
    return re.sub(rf"\b{re.escape(word)}\b", replacement, text, flags=re.I)


def mask(text: str) -> str:
    for name in sorted(_names, key=len, reverse=True):
        text = _word(text, name, _names[name])
    for surname in _surnames:
        text = _word(text, surname, "[SURNAME]")
    for ref in _refs:
        text = _word(text, ref, "REF-" + hashlib.sha256(ref.encode()).hexdigest()[:8])
    for pattern, label in _PATTERNS:
        text = pattern.sub(label, text)
    return text


def unmask(text: str, passengers: list[dict]) -> str:
    for p in passengers:
        text = re.sub(rf"\b{re.escape(p['pax_id'])}\b", p["name"], text)
    return text


def scrub(value):
    """mask() applied through a JSON-like structure; passenger records lose their name and exact age."""
    if isinstance(value, dict):
        out = {k: scrub(v) for k, v in value.items()}
        if "pax_id" in value and "name" in value:
            out["name"] = value["pax_id"]
            if isinstance(value.get("age"), int):
                out["age"] = "child" if value["age"] < 12 else "adult"
        return out
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return mask(value) if isinstance(value, str) else value
