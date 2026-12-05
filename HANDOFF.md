# Handoff

- Goal: see PLAN.md. Track: FDE (software). A teammate builds the recorder. Demo 16:15.
- Done: slice 1. `POST /upload` follows the contract (6 tests, curl evidence in docs/evidence). The worker transcribes
  queued clips with faster-whisper small; segments and FTS5 search are in `data/app.db`. Four mock meetings imported.
- Done: slice 2. Dashboard at http://localhost:8000: recordings by day, transcript lines that seek the audio, search with
  highlighted words, phone layout under 900px. A live curl upload showed in the list after 4.5 s, transcribed by 7.5 s.
  Screenshot in docs/evidence/dashboard.jpg.
- Next: slice 3, summaries and action items through `app/llm.py`.
- Keys: the Vyohm key is for the app's data processing only, in `.env`.
  A second Vyohm key also works; ask which one Vyohm wants the app to use.
- Run: `.venv\Scripts\python -m app`, then `.venv\Scripts\python -m app.ingest data\mock-recordings\manifest.json`.
- Gotchas: av is pinned to 18.1.1 (see docs/NOTES.md). C: is nearly full; models stay in `models/`, the pip cache on E:.
  Windows firewall must allow port 8000 for the recorder. Failed recordings stay failed until re-queued.
