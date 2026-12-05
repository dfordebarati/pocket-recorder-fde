# Handoff

- Goal: see PLAN.md. Track: FDE (software). A teammate builds the recorder. Demo 16:15.
- Done: slice 1. `POST /upload` follows the contract (6 tests, curl evidence in docs/evidence). The worker transcribes
  queued clips with faster-whisper small; segments and FTS5 search are in `data/app.db`. Four mock meetings imported.
- Next: slice 2, the dashboard (load the premium-ui skill first). Then slice 3 with Claude (read the claude-api skill first).
- Keys: the Vyohm key is for the app's data processing only, in `.env`. Claude Code runs on Debarati's own plan.
  A second Vyohm key (ending e59wAA) also works; ask which one Vyohm wants the app to use.
- Run: `.venv\Scripts\python -m app`, then `.venv\Scripts\python -m app.ingest data\mock-recordings\manifest.json`.
- Gotchas: av is pinned to 18.1.1 (see docs/NOTES.md). C: is nearly full; models stay in `models/`, the pip cache on E:.
  Windows firewall must allow port 8000 for the recorder. Failed recordings stay failed until re-queued.
