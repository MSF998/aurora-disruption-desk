"""HTTP surface required by CONTRACT.md. You should not need to change this file much.
Run:  uv run uvicorn app.main:app --port 8000 --reload
"""
from __future__ import annotations

import time

from fastapi import FastAPI, Response

from app import analytics
from app.agent import Agent
from app.contract import ChatRequest, ChatResponse, start_trace

app = FastAPI(title="Buildathon assistant")
agent = Agent()


@app.on_event("startup")
async def _startup() -> None:
    await agent.startup()  # load models, open DBs, check that indexes exist


@app.get("/healthz")
async def healthz(response: Response):
    if not agent.ready:
        response.status_code = 503
    return {"ok": agent.ready}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> ChatResponse:
    started = time.perf_counter()
    trace = start_trace()
    turn = analytics.start_turn()
    resp = await agent.handle_turn(req)
    resp.tool_calls = trace  # the trace is authoritative; tools record themselves via @traced_tool
    analytics.record("turn", session_id=req.session_id, booking_ref=req.context.get("booking_ref"),
                     context=req.context, message=req.message,
                     latency_ms=int((time.perf_counter() - started) * 1000),
                     **resp.model_dump(exclude={"tool_calls"}), **turn)
    return resp


@app.post("/reset")
async def reset(body: dict):
    agent.reset(body.get("session_id", ""))
    analytics.record("reset", session_id=body.get("session_id", ""))
    return {"ok": True}
