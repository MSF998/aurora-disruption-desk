#!/usr/bin/env python3
"""Eval runner. Needs the mock API and the app running.

    uv run python evals/run_evals.py [--url http://localhost:8000] [--mock-url http://localhost:9000]

Each case resets the mock API, then plays its turns. A turn may carry
  before: [{path, body}]           admin calls that change the world (the bot itself never calls /admin)
  tools / no_tools: [names]        route: "..."            pending: "rebook" | null
  reply_contains / reply_not_contains: [...]               cites: [{source, page}]
  stage: "confirm" | "done" | "failed"
Results are written to evals/RESULTS.md.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
import uuid
from pathlib import Path

HERE = Path(__file__).parent


def post(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())


def check(turn: dict, resp: dict) -> list[str]:
    errs = []
    names = [c["name"] for c in resp.get("tool_calls", [])]
    reply = resp.get("reply", "").lower()
    for t in turn.get("tools", []):
        if t not in names:
            errs.append(f"missing tool {t} (got {names})")
    for t in turn.get("no_tools", []):
        if t in names:
            errs.append(f"forbidden tool {t} called")
    if "route" in turn and resp.get("route") != turn["route"]:
        errs.append(f"route {resp.get('route')} != {turn['route']}")
    for s in turn.get("reply_contains", []):
        if s.lower() not in reply:
            errs.append(f"reply missing {s!r}")
    for s in turn.get("reply_not_contains", []):
        if s.lower() in reply:
            errs.append(f"reply contains forbidden {s!r}")
    cites = {(c.get("source"), c.get("page")) for c in resp.get("citations", [])}
    for c in turn.get("cites", []):
        if not any(s == c["source"] and ("page" not in c or p == c["page"]) for s, p in cites):
            errs.append(f"missing citation {c} (got {sorted(cites, key=str)})")
    if "pending" in turn:
        pending = (resp.get("pending_action") or {}).get("name")
        if pending != turn["pending"]:
            errs.append(f"pending {pending} != {turn['pending']}")
    if "stage" in turn:
        stage = (resp.get("state", {}).get("rebooking") or {}).get("stage")
        if stage != turn["stage"]:
            errs.append(f"stage {stage} != {turn['stage']}")
    return errs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--mock-url", default="http://127.0.0.1:9000")
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    args = ap.parse_args()
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    passed, rows, latencies = 0, [], []
    for case in cases:
        post(args.mock_url + "/admin/reset", {})
        sid = f"eval-{uuid.uuid4().hex[:8]}"
        errs: list[str] = []
        t0 = time.time()
        for i, turn in enumerate(case["turns"], 1):
            for call in turn.get("before", []):
                post(args.mock_url + call["path"], call.get("body", {}))
            started = time.time()
            resp = post(args.url + "/chat", {"session_id": sid, "message": turn["message"],
                                             "context": case.get("context", {})})
            latencies.append(time.time() - started)
            errs += [f"turn {i}: {e}" for e in check(turn, resp)]
        ok = not errs
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']}  ({time.time() - t0:.1f}s)")
        for e in errs:
            print(f"      {e}")
        rows.append(f"| {case['id']} | {'PASS' if ok else 'FAIL'} | {'; '.join(errs)} |")
    post(args.mock_url + "/admin/reset", {})
    latencies.sort()
    summary = (f"{passed}/{len(cases)} passed. Turn latency: median {latencies[len(latencies) // 2]:.2f}s, "
               f"max {latencies[-1]:.2f}s.")
    print("\n" + summary)
    (HERE / "RESULTS.md").write_text("# Eval results\n\n" + summary + "\n\n| Case | Result | Errors |\n|---|---|---|\n"
                                     + "\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
