# Runbook

## What runs

| Service | Port | Start command | Needed for |
|---|---|---|---|
| Mock airline API | 9000 | `uv run uvicorn mock_api.server:app --port 9000` | everything |
| Chat service | 8000 | `uv run uvicorn app.main:app --port 8000` | everything |
| Test console | 8501 | `uv run streamlit run ui/streamlit_app.py` | testing |
| Passenger page | 8502 | `uv run streamlit run ui/passenger_app.py --server.port 8502` | demo |

Start the mock API first, then the chat service. Each command holds its terminal; stop it with Ctrl+C.

## First-time setup

```bash
uv sync                      # Python 3.12, set by .python-version
cp .env.example .env         # then add OPENROUTER_API_KEY
```

The first start downloads the embedding model (`BAAI/bge-small-en-v1.5`). No Docker is needed.

| Setting in `.env` | Default | Note |
|---|---|---|
| `OPENROUTER_API_KEY` | none | Without it the bot uses keyword rules and quotes whole pages |
| `LLM_MODEL` | `openai/gpt-4o-mini` | |
| `MOCK_API_URL` | `http://127.0.0.1:9000` | |
| `ANALYTICS_PATH` | `logs/events.jsonl` | |
| `SESSIONS_DIR` | `sessions/` | |

## Check it is healthy

```bash
curl http://127.0.0.1:8000/healthz    # {"ok":true} once the document index is built
curl http://127.0.0.1:9000/clock      # the sandbox time
```

## Test

```bash
uv run pytest -q                      # no services or API key needed
uv run python evals/run_evals.py      # needs both services; writes evals/RESULTS.md
```

**The eval runner resets the mock airline** (flights, bookings, holds). To leave your demo world alone, run a second
pair on spare ports and pass `--url http://127.0.0.1:8001 --mock-url http://127.0.0.1:9001`, starting that chat service
with `MOCK_API_URL=http://127.0.0.1:9001`.

## Drive a disruption by hand

```bash
curl -X POST http://127.0.0.1:9000/admin/flights/AU207/2026-12-10 -H "Content-Type: application/json" -d '{"status":"cancelled","cause_code":"TECH"}'
curl -X POST http://127.0.0.1:9000/admin/clock/advance -H "Content-Type: application/json" -d '{"minutes":11}'   # expire seat holds
curl -X POST http://127.0.0.1:9000/admin/reset
```

## Problems

| Symptom | Cause and fix |
|---|---|
| "I couldn't check that just now" | The mock API is down. Check port 9000; the `error` field in the log names the failure |
| `/healthz` does not answer | Still downloading or loading the embedding model |
| Odd intent, or rule answers quote a whole page | Model calls failing. Look for `"ok": false` under `model_calls` in the log; check the key and model name |
| Replies take seconds longer than usual | Slow model. Each call gives up after about 8 s and falls back |
| "yes" says nothing was rebooked | The hold expired, a flight changed, or the mock API restarted. Ask for the options again |
| Port already in use (Windows) | `netstat -ano \| findstr :8000`, then `taskkill /PID <pid> /F` |
| Install fails on `onnxruntime` | Wrong Python. Use 3.11 to 3.13 |

## Data on disk

| Folder | Holds | Notes |
|---|---|---|
| `logs/` | One JSON line per turn, model call and test-console change | Git-ignored; grows without limit |
| `sessions/` | One JSON file per chat | Git-ignored; removed by `POST /reset` |

Names and booking references are masked in both. Files written before masking was added are not; delete them if that
matters. Restarting the chat service keeps conversations. Restarting the mock API loses bookings and holds.
