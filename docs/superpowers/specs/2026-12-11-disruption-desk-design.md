# Aurora disruption desk: design

## Intent
A chat service for a booking contact on a disruption day, built for Brief 5 (see `README.md`, `CONTRACT.md`) inside a
2-hour timebox and run against hidden scenarios.

**Goals:** pass the three automatic fails (stale status, compensation without reductions, child separated from adults);
correct routing and tool trace; multi-turn state; cited answers locked to the fare family.
**Non-goals:** UI, persistence across restarts, taking payments. Care entitlements (§10) only if time remains.
**Anti-goals:** a fluent reply with an unverified number; a rebooking without an explicit yes; a faked tool trace.

## Approaches
| Option | Trade-off |
|---|---|
| **A. Code decides, model reads and writes (chosen)** | Rules are guaranteed; odd phrasing may get a clarifying question. |
| B. Model picks the tools | More flexible; a small model can skip a status check or garble a number. |
| C. LangGraph agent | Matches the suggested stack; slower to set up and debug. |

## Constraints
Python in the existing skeleton; `CONTRACT.md` unchanged; required tool names; `booking_ref` only from context; no model
arithmetic or time maths; no caching of live status across turns; only `/clock` for "now".

## Parts
**Model and retrieval.** The language model is called through OpenRouter (hosted APIs are allowed by the brief).
`OPENROUTER_API_KEY` and `LLM_MODEL` are read from `.env`, never written into code, logs, traces or evals. Embeddings
and search stay local. Passenger names and messages from the sample data are sent to OpenRouter. Chroma with `BAAI/bge-small-en-v1.5`; one chunk per page or section, tables
kept whole; metadata `source, page, section, doc_type, fare_family` (family read from the document's title).

**Turn flow.**
1. Another booking reference in the message: `refuse`.
2. A pending rebooking and an explicit yes or no, matched by fixed patterns, not by the model: act on it.
3. Otherwise the model returns JSON `{intent, flight_no, assignments}`; keyword rules take over if that fails.
4. Intent maps to `rag`, `tool`, `workflow`, `clarify`, `refuse` or `smalltalk`.

**State** (dict per session): history, last flight discussed, rebooking draft, pending action. A changed `booking_ref`
clears it. Flight status and seats are never stored as facts.

**Policy answers.** `get_booking`, then `retrieve` filtered to that family plus the general documents. Questions about
changes or refunds also read the flight status; if disrupted, §9 is retrieved and wins. The model writes from the
retrieved text only; if the reply contains a number not in that text, the passage is quoted instead.

**Disrupted** means cancelled, or departure delay of 180 minutes or more (§9.1, §9.4).

**Live answers.** Status, options and amounts are written from templates. Flight date comes from the booking, because
the API otherwise returns the latest date.

**Compensation** (pure functions, constants cite policy p.2 and p.4).
- Band by distance: A up to 1500 km €250 (2 h), B up to 3500 km €400 (3 h), C above €600 (4 h).
- Extraordinary causes `WX ATC SEC BIRD MED`: €0.
- Cancellation: paid if notice is under 14 days; halved if rerouted arrival delay is within the band's hours.
- Delay: paid from 180 minutes arrival delay; halved for band C under 240, or if rerouted within the band's hours.
- Delay is measured against the original scheduled arrival, per passenger.
- Not yet arrived or rerouted: the amount is labelled provisional and the halving condition is stated.

**Rebooking** (plain Python state machine: `options → holding → confirm → done | failed`).
- Options list live seats and flag when the group cannot fit on one flight.
- `validate_plan`: after the move, every child under 12 shares a flight with someone aged 16+ from the booking,
  counting passengers who stay put. Invalid plans are refused before any hold, however hard the user insists.
- Hold per flight. If any hold fails, say so, offer what is left, set no pending action.
- On yes: re-check the target flights' status (the mock `rebook` does not), then `rebook`. On 410 or cancellation,
  report failure, search again and offer new options.
- A changed plan replaces the pending action.

**Errors.** API or model failure produces an honest "I couldn't check that", never a guessed value.

**Testing.** Unit tests for compensation, delay minutes and the children rule. Eval cases through `/chat`: Light bag
answer with citation, cancellation mid-chat, K7QX2M child split refused, R4TL8N compensation (CREW, 145 min, €200),
W2PZ5K weather (€0), expired hold, other-booking request. The eval runner may use `/admin`; the bot never does.
Output goes to `evals/RESULTS.md`; then `NOTES.md`.

**Build order:** compensation and children rule → agent flow and live tools → rebooking → retrieval → evals and notes.

## Builder's calls (please check)
- **Delay under 3 hours:** the chat quotes the fare-rule fee and fare difference and does **not** hold or rebook,
  because the API cannot take payment.
- A missing notification time counts as short notice. A missing cause code means the amount is "not yet determined".
- The contact choosing a split is the agreement required by §9.5.
- Everything else (module layout, prompts, wording) is left to the builder.
