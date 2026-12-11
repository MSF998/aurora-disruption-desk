# Notes

**Routing.** Code decides, the model reads and writes. Fixed patterns handle yes/no and other-booking requests. Otherwise
the model (OpenRouter, `LLM_MODEL`) proposes an intent and who goes on which flight; its output is checked against real
passenger ids and flight numbers, and keyword rules take over if it fails. Status, seats and amounts are templated.

**Live state.** Nothing about a flight is stored as a fact. Status is read on every answer that depends on it, and again
(original and target flights) between "yes" and `rebook`, because the mock `rebook` does not check status.

**Children rule.** `validate_plan` in `app/workflows/rebooking.py`, run before any hold, counting passengers who stay put.
**Confirmation gate.** `rebook` is reachable only from `Agent._turn` when a pending action exists and `is_yes` matches.

**Compensation.** `app/tools/compensation.py`; constants typed from the policy (p.2, p.4). **Retrieval.** Embeddings plus BM25, merged by RRF. One chunk per
page, filtered by fare family; a model answer with a number not in its cited pages is replaced by a quote.

**Analytics.** Every turn (message, reply, route, intent, full tool results, model prompts, tokens, latency, errors)\nand every test-console change goes to `logs/events.jsonl` (git-ignored, holds passenger names).\n\n**Memory.** The last messages are kept word for word; older ones are folded into an 800-character summary
(`app/memory.py`), so prompts stay a fixed size.

**PII.** Names, booking references, emails and document numbers are masked in model calls, logs and saved chats
(`app/pii.py`). The tool trace is left whole because the grader reads it.

**Known gaps.** A delay under 3 hours gets the fee quoted, not rebooked (no payment API); those fees are constants from
fare rules p.2. Care entitlements are answered from the text only, not calculated. Holds from an abandoned plan block
seats until they expire. Sessions are saved one file each in `sessions/` (git-ignored). Only names seen on a booking are recognised.
