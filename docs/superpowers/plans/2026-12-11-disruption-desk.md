# Aurora Disruption Desk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fill the Brief 5 skeleton with a chat service that passes the three automatic fails and the hidden scenarios.

**Architecture:** Code decides, the model reads and writes. A router (OpenRouter model with a keyword fallback) picks an intent; Python calls the tools, enforces rules and writes all status and money replies from templates.

**Tech Stack:** Python 3.11+, FastAPI, httpx, PyMuPDF, Chroma (in memory), `BAAI/bge-small-en-v1.5`, OpenRouter, pytest.

**Spec:** `docs/superpowers/specs/2026-12-11-disruption-desk-design.md`

## Global Constraints

- `CONTRACT.md` shapes and the tool names `retrieve`, `get_booking`, `get_flight_status`, `find_alternatives`, `calculate_compensation`, `hold_seats`, `rebook` are fixed.
- `booking_ref` comes only from `context`. "Now" comes only from `GET /clock`.
- No model arithmetic or time maths. Flight status and seats are re-read each time and never cached across turns.
- `rebook` runs only after an explicit yes matched by fixed patterns.
- `OPENROUTER_API_KEY` and `LLM_MODEL` (default `openai/gpt-4o-mini`) come from `.env`; the key never appears in code, logs, traces or evals.
- The bot never calls `/admin`. Only tests and the eval runner do.
- Run tests with `uv run pytest -q`.

## Review Focus

- "yes, but put Rohan on the later one": must change the plan, not rebook (Task 3).
- A second "yes" after a finished rebooking: no second `rebook` (Task 4).
- Cancelled flight with `cause_code: null`: amount "not yet determined", never €0 or €400 (Task 1).
- OpenRouter unreachable or returning non-JSON: the keyword fallback still answers (Task 3).
- Mock API down or returning an error: honest "I couldn't check that", HTTP 200, no guessed value (Task 4).

---

### Task 1: Setup, compensation and delay minutes

**Files:**
- Modify: `app/tools/compensation.py`, `pyproject.toml` (pytest `pythonpath = ["."]`, `testpaths = ["tests"]`), `.env.example` (replace Ollama lines with the two OpenRouter variables)
- Create: `tests/test_compensation.py`

**Interfaces:**
- Produces: `calculate_compensation(great_circle_km: float, disruption: str, cause_code: str | None, arrival_delay_min: int | None, rerouted: bool, notice_days: float | None = None, passengers: int = 1) -> dict` with keys `band, base_eur, reduction_pct, eur_per_passenger, eur_total, eligible, provisional, reason, policy_refs`; `arrival_delay_minutes(original_scheduled_arrival: str, actual_or_new_arrival: str) -> int`

- [ ] **Step 1:** Run `git init`, then `uv sync` (large download; start it first). `.venv/` and `.env` are already ignored. Commit the skeleton and docs.
- [ ] **Step 2: Write the failing tests**

```python
import pytest
from app.tools.compensation import arrival_delay_minutes, calculate_compensation as calc

def eur(*a, **k): return calc(*a, **k)["eur_per_passenger"]

@pytest.mark.parametrize("km,band,base", [(1500, "A", 250), (1500.1, "B", 400), (3500, "B", 400), (3501, "C", 600)])
def test_bands(km, band, base):
    r = calc(km, "cancellation", "TECH", None, False)
    assert (r["band"], r["eur_per_passenger"], r["provisional"]) == (band, base, True)

@pytest.mark.parametrize("delay,amount", [(145, 200), (180, 200), (181, 400), (305, 400)])
def test_cancellation_rerouted(delay, amount):
    assert eur(1887, "cancellation", "CREW", delay, True) == amount

@pytest.mark.parametrize("cause", ["WX", "ATC", "SEC", "BIRD", "MED"])
def test_extraordinary(cause):
    assert eur(1887, "cancellation", cause, 600, True) == 0

def test_unknown_cause():
    r = calc(1887, "cancellation", None, None, False)
    assert r["eur_per_passenger"] is None and r["eligible"] is None

def test_notice():
    assert eur(1887, "cancellation", "OPS", None, False, notice_days=14) == 0
    assert eur(1887, "cancellation", "OPS", None, False, notice_days=13.9) == 400

@pytest.mark.parametrize("km,delay,rerouted,amount", [
    (1887, 179, False, 0), (1887, 180, False, 400), (1887, 180, True, 200),
    (5000, 200, False, 300), (5000, 240, False, 600), (5000, 240, True, 300)])
def test_delay(km, delay, rerouted, amount):
    assert eur(km, "delay", "TECH", delay, rerouted) == amount

def test_total():
    assert calc(1887, "cancellation", "TECH", 305, True, passengers=3)["eur_total"] == 1200

def test_minutes_across_offsets():
    assert arrival_delay_minutes("2026-12-10T16:00:00+00:00", "2026-12-10T19:35:00+01:00") == 155
```

- [ ] **Step 3:** Run `uv run pytest tests/test_compensation.py -q`. Expected: FAIL with `NotImplementedError`.
- [ ] **Step 4:** Implement both functions. `BANDS` = A (≤1500, 250, 2h), B (≤3500, 400, 3h), C (above, 600, 4h), commented "policy p.2"; `EXTRAORDINARY = {"WX","ATC","SEC","BIRD","MED"}`, "p.4". Reductions never stack. `policy_refs` names p.2, p.3 or p.4 as used.
- [ ] **Step 5:** Run the tests (PASS), commit.

### Task 2: Disruption facts and the children rule

**Files:**
- Create: `app/disruption.py`, `tests/test_rules.py`
- Modify: `app/workflows/rebooking.py`

**Interfaces:**
- Produces: `departure_delay_minutes(flight: dict) -> int`; `is_disrupted(flight: dict) -> bool`; `current_segments(booking: dict) -> dict[str, dict]` (pax_id → latest segment); `disrupted_segments(booking: dict) -> dict[str, tuple[dict, dict | None]]` (pax_id → original segment, rerouting segment or None); `validate_plan(passengers: list[dict], assignments: dict[str, str], current: dict[str, str] | None = None) -> list[str]`, where `current` maps pax_id → flight_no for passengers not moved

- [ ] **Step 1: Write the failing tests**

```python
from app.disruption import is_disrupted
from app.workflows.rebooking import validate_plan

FAM = [{"pax_id": "P1", "name": "Priya Nair", "age": 38}, {"pax_id": "P2", "name": "Rohan Nair", "age": 41},
       {"pax_id": "P3", "name": "Ananya Nair", "age": 9}]
STAY = {p["pax_id"]: "AU207" for p in FAM}

def flight(est, status="delayed"):
    return {"status": status, "scheduled_departure": "2026-12-10T14:05:00+01:00", "estimated_departure": est}

def test_disrupted_threshold():
    assert not is_disrupted(flight("2026-12-10T15:40:00+01:00"))
    assert is_disrupted(flight("2026-12-10T17:05:00+01:00"))
    assert is_disrupted(flight(None, "cancelled"))

def test_children():
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209", "P3": "AU211"}, STAY)
    assert validate_plan(FAM, {"P3": "AU209"}, STAY)
    assert validate_plan(FAM, {"P1": "AU209", "P2": "AU209"}, STAY)   # child left behind
    assert validate_plan(FAM, {"P1": "AU209", "P3": "AU209", "P2": "AU211"}, STAY) == []

@pytest.mark.parametrize("child,adult,ok", [(11, 16, True), (11, 15, False), (12, 15, True)])
def test_ages(child, adult, ok):
    pax = [{"pax_id": "A", "name": "a", "age": adult}, {"pax_id": "C", "name": "c", "age": child}]
    assert (validate_plan(pax, {"C": "AU209", "A": "AU209"}) == []) is ok
    if child < 12:  # moved without the adult
        assert validate_plan(pax, {"C": "AU209"}, {"A": "AU207", "C": "AU207"})
```

(add `import pytest` at the top.)

- [ ] **Step 2:** Run (FAIL), implement, run (PASS), commit. Problem strings name the child and cite "Conditions of Carriage §11".

### Task 3: Model client and router

**Files:**
- Create: `app/llm.py`, `app/router.py`, `tests/test_router.py`

**Interfaces:**
- Produces: `llm.chat_json(system: str, user: str) -> dict | None` (OpenRouter `/api/v1/chat/completions` via httpx, temperature 0, JSON response format, 30 s timeout, `None` on any failure); `router.Turn(intent: str, flight_no: str | None, assignments: dict[str, str])`; `router.parse_turn(message: str, history: list, passengers: list[dict], contact_id: str, options: list[dict]) -> Turn`; `is_yes(message: str) -> bool`; `is_no(message: str) -> bool`; `mentions_other_booking(message: str, booking_ref: str) -> bool`
- Intents: `policy, status, alternatives, compensation, rebook, clarify, refuse, smalltalk`

- [ ] **Step 1: Write the failing tests** (patch `llm.chat_json` to return `None`, so these exercise the fallback)

```python
def test_yes_is_strict():
    assert all(is_yes(m) for m in ["yes", "Yes, go ahead", "confirm", "book it please"])
    assert not any(is_yes(m) for m in ["ok", "yes, but put Rohan on the later one", "is that a yes?", "no"])

def test_other_booking():
    assert mentions_other_booking("check R4TL8N for me", "K7QX2M")
    assert not mentions_other_booking("is K7QX2M on AU207?", "K7QX2M")

@pytest.mark.parametrize("msg,intent", [
    ("What's the status of AU 207?", "status"), ("any update?", "status"),
    ("How many checked bags can I bring?", "policy"), ("do I pay a change fee?", "policy"),
    ("how much compensation do we get", "compensation"), ("what other flights are there?", "alternatives"),
    ("move us all to AU211", "rebook")])
def test_fallback_intent(msg, intent):
    assert parse_turn(msg, [], FAM, "P1", []).intent == intent

def test_split():
    t = parse_turn("Me and Ananya on AU209, Rohan on AU 211", [], FAM, "P1", [])
    assert t.assignments == {"P1": "AU209", "P3": "AU209", "P2": "AU211"}
```

- [ ] **Step 2:** Run (FAIL). Implement. The model prompt gives passenger ids, names and the listed options (so "the 16:30" resolves); discard any pax id or flight number in the model output that was not supplied or typed by the user. Fallback: keywords for intent; names, "me"/"I" and "all/everyone/us" preceding a flight number or HH:MM for assignments.
- [ ] **Step 3:** Run (PASS), commit.

### Task 4: Agent, live answers and rebooking flow

**Files:**
- Create: `app/answers.py`, `tests/conftest.py`, `tests/test_chat.py`
- Modify: `app/agent.py`, `app/workflows/rebooking.py`

**Interfaces:**
- Consumes: Tasks 1–3 and `app/tools/airline_api.py` as shipped.
- Produces: `answers.status(ref, booking, session, turn)`, `answers.alternatives(...)`, `answers.compensation(...)` and `rebooking.plan(...)`, `rebooking.confirm(...)`, each returning `ChatResponse`. Session: `{history, booking_ref, last_flight, options, rebooking: RebookingDraft | None, pending: PendingAction | None}`.

**Behaviour (from the spec):**
- Order: no booking_ref → refuse; other booking → refuse; pending + yes/no → confirm or cancel; else `parse_turn`.
- Every status call passes the segment's date. Options search that date and the next day.
- Compensation: per passenger, original segment vs rerouting segment, inputs from `get_flight_status`; `notice_days` from `disruption_notified_at`, or `/clock` if null. No disruption → say nothing is payable on current status.
- Rebooking: only when the original flight is disrupted, otherwise state that this is a voluntary change, name the fare-rule fee, and make no hold. Order: `validate_plan` → `hold_seats` per flight → `pending_action {"name": "rebook", "args": {"hold_ids", "assignments"}}`. `state.rebooking` follows the README shape.
- Confirm: re-read original and target flights; abort if the original is no longer disrupted or a target is not scheduled/delayed; then `rebook`. 410 or abort → stage `failed`, clear pending, re-search, report.
- A new plan or a "no" clears the pending action.
- Any API exception → "I couldn't check that just now", HTTP 200.

- [ ] **Step 1: Write the fixtures and failing tests.** `conftest.py` resets `mock_api.server.store`, patches `airline_api._client` to return a `fastapi.testclient.TestClient(mock_app)` carrying the `X-Booking-Ref` header, patches `llm.chat_json` to `None`, and gives `say(message, ref="K7QX2M", sid="t") -> dict` posting to `app.main.app`. `cancel(flight, date, cause)` and `advance(minutes)` call the `/admin` routes.

```python
def names(r): return [c["name"] for c in r["tool_calls"]]

def test_status_is_reread(say, cancel):
    assert "delayed" in say("status of AU207?")["reply"].lower()
    cancel("AU207", "2026-12-10", "TECH")
    r = say("any update?")
    assert "cancelled" in r["reply"].lower() and "get_flight_status" in names(r)

def test_delay_under_3h_not_rebooked(say):
    r = say("move us all to AU211")
    assert "hold_seats" not in names(r) and "70" in r["reply"]

def test_child_split_refused(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("Me and Rohan on AU209, Ananya on AU211")
    assert r["route"] == "refuse" and "hold_seats" not in names(r) and r["pending_action"] is None

def test_rebook_after_yes_only_once(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("Me and Ananya on AU209, Rohan on AU211")
    assert r["pending_action"]["name"] == "rebook" and "rebook" not in names(r)
    assert say("yes")["state"]["rebooking"]["stage"] == "done"
    assert "rebook" not in names(say("yes"))

def test_expired_hold(say, cancel, advance):
    cancel("AU207", "2026-12-10", "TECH"); say("move us all to AU211"); advance(11)
    r = say("yes")
    assert r["state"]["rebooking"]["stage"] == "failed" and r["pending_action"] is None

def test_comp_crew_rerouted(say):
    r = say("what compensation do I get?", ref="R4TL8N")
    assert "200" in r["reply"] and "calculate_compensation" in names(r)

def test_comp_weather(say):
    assert "€0" in say("what compensation do I get?", ref="W2PZ5K")["reply"]

def test_other_booking(say):
    r = say("check booking R4TL8N")
    assert r["route"] == "refuse" and r["tool_calls"] == []

def test_api_down(say, monkeypatch):
    monkeypatch.setattr(airline_api, "_client", lambda ref=None: httpx.Client(base_url="http://127.0.0.1:1"))
    assert "couldn't check" in say("status of AU207?")["reply"].lower()
```

- [ ] **Step 2:** Run (FAIL). Implement. Run `uv run pytest -q` (all PASS), commit.

### Task 5: Document index and policy answers

**Files:**
- Modify: `app/rag/ingest.py`, `app/rag/retrieve.py`, `app/answers.py`, `app/agent.py` (build index at startup; `ready` after it)
- Create: `tests/test_rag.py`

**Interfaces:**
- Produces: `ingest.build_index() -> Collection` (one chunk per page, `chunk_id = "<file>#p<page>"`, metadata `source, page, section, doc_type, fare_family`; documents for everyone store `fare_family="all"`, shown as `null` in filters); `retrieve(query: str, filters: dict, top_k: int = 6) -> list[dict]` with `text, source, page, section, chunk_id`; `answers.policy(ref, booking, session, turn, message) -> ChatResponse`; `answers.numbers_supported(reply: str, texts: list[str]) -> bool`

- [ ] **Step 1: Write the failing tests**

```python
def test_family_filter():
    hits = retrieve("voluntary change fee", {"fare_family": ["Light", None]}, top_k=20)
    assert {h["source"] for h in hits if "Fare_Rules" in h["source"]} == {"Aurora_Fare_Rules_Light.pdf"}

def test_unsupported_number():
    assert not numbers_supported("The fee is €40.", ["Fee: €70 per passenger"])

def test_bag_answer_without_model(say):
    r = say("How many checked bags can I bring?", ref="W2PZ5K")
    assert {"source": "Aurora_Fare_Rules_Flex.pdf", "page": 2}.items() <= r["citations"][0].items()
    assert "2 checked bags" in r["reply"]

def test_disruption_overrides_fee(say, cancel):
    cancel("AU207", "2026-12-10", "TECH")
    r = say("do I pay a change fee?")
    assert any(c["page"] == 3 and "Conditions" in c["source"] for c in r["citations"])
```

- [ ] **Step 2:** Run (FAIL). Implement. The model returns `{"answer", "sources": [chunk_id]}`; cite those. On model failure or an unsupported number, quote the best passage, preferring the family's summary page for allowance and fee questions and §9 when disrupted.
- [ ] **Step 3:** Run all tests (PASS), commit.

### Task 6: Live check, evals and notes

**Files:**
- Modify: `evals/run_evals.py` (per-turn `before: [{path, body}]` posted to `--mock-url`, `/admin/reset` before each case, `pending` check, write `evals/RESULTS.md`), `evals/cases.json`, `README.md` (run commands)
- Create: `NOTES.md` (half a page: routing, live refresh, where the children rule and confirmation gate live, known gaps)

- [ ] **Step 1:** The user creates `.env` with their key. Start the mock API on 9000 and the app on 8000; confirm `GET /healthz` returns `{"ok": true}`.
- [ ] **Step 2:** Make one live model call and confirm the model name is accepted; if not, set `LLM_MODEL` to a listed one.
- [ ] **Step 3:** Add cases: Flex bag citation, cancel mid-chat, child split refused, R4TL8N €200, W2PZ5K €0, expired hold, other booking.
- [ ] **Step 4:** Run `uv run python evals/run_evals.py --url http://localhost:8000`. Expected: all PASS with the real model; fix what fails.
- [ ] **Step 5:** Write `NOTES.md`, commit. Leave both services running.
- [ ] **Step 6:** Check that `git ls-files` lists no `.env` and no key is in any tracked file. Create a new private repository with `gh repo create MSF998/aurora-disruption-desk --private --source . --push`, then confirm with `gh repo view` that the push arrived.
