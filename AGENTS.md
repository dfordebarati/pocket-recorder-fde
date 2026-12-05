# Pocket Recorder: agent and dashboard

Software half of the Vyohm AI Pocket Recorder challenge (FDE track). A recorder, built by my teammate,
posts voice clips to this server. The server transcribes them, pulls out summaries, action items,
meetings and people, and a dashboard on localhost lets a busy founder browse, search and ask questions
that are answered with sources. The full brief is in `docs-private/brief.html` (not committed).

## Stack
- Python 3.12, FastAPI, uvicorn: one process runs the upload API, the background worker and the dashboard.
- SQLite with FTS5 for storage and full-text search, in `data/app.db`.
- faster-whisper on CPU (int8) for speech to text. Models download to `models/`, never to C:.
- LLM: see DECISIONS.md. Only `app/llm.py` talks to the provider.
- Dashboard: static HTML, CSS and vanilla JS in `static/`, calling the JSON API. No build step.

## Layout
- `app/` server code, one job per file
- `static/` dashboard
- `tests/` pytest
- `docs/` NOTES.md (problems, measurements) and `evidence/` (test output, screenshots)

## Commands (PowerShell, from the repo root)
```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env                                      # then fill in the key
powershell -ExecutionPolicy Bypass -File scripts\make-mock-recordings.ps1   # spoken test meetings
.venv\Scripts\python -m app.ingest sample-recordings\manifest.json
.venv\Scripts\python -m app                                 # dashboard on http://localhost:8000
.venv\Scripts\python -m pytest
```

## Rules
- The upload contract in the brief is fixed: `POST /upload`, multipart fields `audio`, `device_id`,
  `recorded_at`, `duration_ms`, `battery_pct`; `201` with `{"id", "status": "saved"}`. Never change it.
- The agent never acts without the user's Confirm. There is no email sending code, only saved drafts.
- Answers cite real transcript segments only. When nothing relevant is found, say the recordings do not contain it.
- Secrets live in `.env` only. Never commit audio, the database, models, `.env` or `docs-private/`.
- Commit after each working slice. Messages are two or three lowercase words with no trailers.
- No em or en dashes in docs or UI copy.
- Keep PLAN.md, DECISIONS.md and HANDOFF.md current at every commit.
