"""OpenRouter chat client. Returns None on any failure so callers fall back to rules."""
from __future__ import annotations

import json
import logging
import os

import httpx
from dotenv import load_dotenv

load_dotenv()

URL = "https://openrouter.ai/api/v1/chat/completions"
log = logging.getLogger(__name__)


def chat_json(system: str, user: str) -> dict | None:
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return None
    try:
        r = httpx.post(URL, timeout=30, headers={"Authorization": f"Bearer {key}"}, json={
            "model": os.getenv("LLM_MODEL") or "openai/gpt-4o-mini", "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"].strip()
        out = json.loads(text.removeprefix("```json").removeprefix("```").removesuffix("```"))
        return out if isinstance(out, dict) else None
    except Exception as e:  # noqa: BLE001 - never log headers or the key
        log.warning("model call failed: %s", type(e).__name__)
        return None
