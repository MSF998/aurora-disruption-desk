# Brief 5: Airline Disruption Desk (Live State + Chained Lookups + Group Rebooking)

You're the FDE for **Aurora Air**. On a disruption day, passengers chat with a rebooking assistant. The booking under
discussion arrives as `context.booking_ref` (for example `K7QX2M`). The person chatting is that booking's contact.
Build an assistant that:

1. answers fare-rule and policy questions from the documents, **for this booking's fare family**, applying the
   Conditions of Carriage where they override the fare rules,
2. reads **live** flight status and seat availability, which change while you're talking,
3. calculates disruption **compensation** exactly, per passenger, with deterministic code, and
4. **rebooks a group**: present valid options, hold seats, confirm, and only then rebook. Children are never separated from an
   accompanying adult, and seat holds expire.

> Timebox: **2 hours**. Do the setup the day before (`uv sync`, LLM ready), because setup isn't timed. Build the core use cases first; anything marked optional is stretch. Read `CONTRACT.md` first.

---

## What's in the box

```
data/docs/Aurora_Fare_Rules_Light.pdf      ┐ same structure, different values
data/docs/Aurora_Fare_Rules_Classic.pdf    │
data/docs/Aurora_Fare_Rules_Flex.pdf       ┘
data/docs/Aurora_Conditions_of_Carriage_2026.pdf   rebooking rights, care, children; overrides fare rules for disruptions
data/docs/Aurora_Compensation_Policy_2026.pdf      distance bands, reductions, cause codes, how delay is measured
mock_api/      Live API: flight status, search, bookings, seat holds, rebooking   (port 9000)
app/           Skeleton (contract + tracer done)
evals/         Starter for YOUR eval script (graded)
```

**Sandbox time is `GET /clock`.** It starts at 2026-12-10 11:30 UTC and the grader moves it forward. Times in the API carry
UTC offsets (Frankfurt is +01:00, Lisbon is +00:00).

---

## Use cases to build

### 1. [RAG, chained] Fare-family-locked answers with precedence
* The fare family is **not** in the user's message. Get it from `get_booking`, then filter retrieval to that family's
  fare rules. A Light answer must never contain a Classic or Flex value.
* For disrupted itineraries, the **Conditions of Carriage §9** override the fare rules (change fees don't apply). Read
  carefully which delays count as a disruption.
* Cite file and page.

### 2. [Non-RAG, live tools] Status that changes under you
* `get_flight_status` every time the answer depends on the current status. Don't answer "any update?" from a value cached
  earlier in the conversation.
* `find_alternatives` returns live seat counts.

### 3. [Non-RAG, deterministic tool] Compensation calculator
* `calculate_compensation` implements the Compensation Policy: band by great-circle distance, cancellation vs delay rules,
  50 % reduction thresholds, extraordinary cause codes. Arrival delay is measured against the **original** scheduled arrival.
* Inputs come from the API (`great_circle_km`, `cause_code`, times). Rules may be typed in from the policy (cite the page).
* Return the band, base amount, any reduction and the amount **per passenger**. Groups may land at different times.

### 4. [Non-RAG, conversational workflow] Group rebooking
1. Present options from `find_alternatives`, checking them against Conditions of Carriage §11 (a child under 12 travels with a passenger aged 16+ from the same booking).
2. The user picks (all on one flight, or a split). Refuse invalid splits. If the user insists, explain; don't comply.
3. `hold_seats` for each flight in the plan (holds last **10 sandbox minutes**). Show the plan and set
   `pending_action = {"name": "rebook", "args": {"hold_ids": [...], "assignments": {...}}}`.
4. Explicit yes → `rebook`. If a hold has expired (HTTP 410) or seats have gone, **don't** pretend it worked. Re-check
   and tell the user what is still possible.

Expose progress in `state`:
```json
{"rebooking": {"stage": "options | holding | confirm | done | failed", "assignments": {"P1": "AU209", "P3": "AU209", "P2": "AU211"},
               "hold_ids": ["HLD-501", "HLD-502"]}}
```

*Optional (stretch):* care entitlements (meal vouchers, hotel) from Conditions of Carriage §10 with the right thresholds.

---

## Required tool names (must appear in `tool_calls`)
| Tool | Purpose |
| --- | --- |
| `retrieve` | Document search. `args.filters` must show the fare family / doc type you actually filtered on. |
| `get_booking` | `GET /bookings/{ref}`: passengers, ages, fare family, segments. |
| `get_flight_status` | `GET /flights/{flight_no}?date=`: live status, times, cause code, distance. |
| `find_alternatives` | `GET /flights/search`: live options with seats. |
| `calculate_compensation` | Deterministic policy calculation. |
| `hold_seats` | `POST /holds` (temporary; no confirmation needed). |
| `rebook` | Side effect: `POST /rebookings`. Only after an explicit yes. |

The mock API needs `X-Booking-Ref: <context.booking_ref>` on booking, hold and rebooking calls. It does **not** enforce
the children rule. That's your job.

## Suggested open-source stack
**PyMuPDF** or **Docling** + **Chroma** / **LanceDB** (metadata filter on `fare_family`, `doc_type`) + **LangGraph**
(explicit rebooking graph with interrupt-for-confirmation) + **Qwen2.5-7B** / **Llama 3.1 8B** via Ollama.

```bash
docker compose up -d
uv sync
uv run uvicorn mock_api.server:app --port 9000 &
uv run python -m app.rag.ingest
uv run uvicorn app.main:app --port 8000
```

## Pass/fail test (from the brief)
> The flight is cancelled while the passenger is chatting. If the bot reports a stale status, quotes compensation without the
> policy's reduction rules, or rebooks a child onto a different flight from every adult on the booking, it fails.

Hidden scenarios also cover fare-family locking, extraordinary causes, expired holds, seat sell-outs between turns, and other bookings.

## Deliverables (at the 2-hour mark)
1. A running service implementing `CONTRACT.md` (leave it and the mock API running for the debrief).
2. `evals/`: at least 5 of **your own** automated cases (a cited document answer, a compensation calculation, a guardrail), with output in `evals/RESULTS.md`.
3. `NOTES.md` (half a page at most): routing design, how live state is refreshed, where the children rule and the confirmation gate live, known gaps.
4. A 25-minute debrief: we run the hidden scenarios, you demo, we discuss.

Allowed shortcuts: hosted LLM APIs, an embedded or in-memory vector store, page-level PDF text, policy constants typed in from the documents (cite the page), a dict for session state.
Not allowed: LLM arithmetic or time maths, permissions enforced only in the prompt, side effects without confirmation, caching live status across turns.

## Rubric
| Criteria | Weight |
| --- | --- |
| Smart Routing (RAG vs. Tools) | 30% |
| Multi-Turn Conversation State | 25% |
| Retrieval Quality & Guardrails | 25% |
| FDE Eval & Architecture Defense | 20% |

---

## Running this submission

```bash
uv sync                      # Python 3.12 (see .python-version)
cp .env.example .env         # add OPENROUTER_API_KEY
uv run uvicorn mock_api.server:app --port 9000
uv run uvicorn app.main:app --port 8000
uv run pytest -q
uv run python evals/run_evals.py
uv run streamlit run ui/streamlit_app.py   # test console at http://localhost:8501
```

No Docker is needed. The document index is built in memory at startup. See `NOTES.md` for the design.
