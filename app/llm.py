"""OpenRouter chat client. Returns None on any failure so callers fall back to rules."""
from __future__ import annotations

import json
import logging
import os
import time

import httpx
from dotenv import load_dotenv

from app import analytics

load_dotenv()

URL = "https://openrouter.ai/api/v1/chat/completions"
log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 8  # a hung model falls back to keyword rules


def chat_json(system: str, user: str) -> dict | None:
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return None
    model = os.getenv("LLM_MODEL") or "openai/gpt-4o-mini"
    call = {"model": model, "system": system, "user": user, "response": None, "usage": None, "ok": False, "error": None}
    started = time.perf_counter()
    try:
        r = httpx.post(URL, timeout=TIMEOUT_SECONDS, headers={"Authorization": f"Bearer {key}"}, json={
            "model": model, "temperature": 0, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        data = r.json()
        call["usage"] = data.get("usage")
        call["response"] = data["choices"][0]["message"]["content"]
        text = call["response"].strip()
        out = json.loads(text.removeprefix("```json").removeprefix("```").removesuffix("```"))
        call["ok"] = isinstance(out, dict)
        return out if call["ok"] else None
    except Exception as e:  # noqa: BLE001 - never log headers or the key
        call["error"] = type(e).__name__
        log.warning("model call failed: %s", type(e).__name__)
        return None
    finally:
        call["latency_ms"] = int((time.perf_counter() - started) * 1000)
        analytics.add("model_calls", call)
