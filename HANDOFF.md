# Handoff

- Goal: see PLAN.md. Track: FDE (software). A teammate builds the recorder. Demo 16:15.
- Done: slice 1. `POST /upload` follows the contract (6 tests, curl evidence in docs/evidence). The worker transcribes
  queued clips with faster-whisper small; segments and FTS5 search are in `data/app.db`. Four mock meetings imported.
- Done: slice 2. Dashboard at http://localhost:8000: recordings by day, transcript lines that seek the audio, search with
  highlighted words, phone layout under 900px. A live curl upload showed in the list after 4.5 s, transcribed by 7.5 s.
  Screenshot in docs/evidence/dashboard.jpg.
- Done: slice 3. After transcription the worker sends the transcript to Claude (`app/analyse.py`, `app/llm.py`) and stores
  title, summary, action items, meetings and people. Every item links to the second it was said. 10 tests pass.
- Done: slice 4. The Ask view (`#/ask`) sends questions to `app/agent.py`, which searches with read-only tools and
  answers with numbered sources that open the recording at that second. Anything without a real source becomes
  "I could not find that in your recordings." 15 tests pass. Sample answers in docs/evidence/chat-answers.txt.
- Done: slice 5. The chat can propose a calendar event or an email draft (`app/actions.py`). Each is stored as proposed,
  shown with Confirm and Cancel, and listed on the Saved page (`#/saved`) once confirmed. The app has no code that
  sends mail; a test checks for it. 24 tests pass.
- Done: README, a fresh clone and install from GitHub on E: (tests pass), and a fresh-eyes review whose crashes
  are fixed with tests (docs/NOTES.md).
- Done: a live clip through the running server (transcribed and analysed 12 s after upload, chat answered
  with the right source), and the upload
  now accepts an audio part sent without a filename (docs/NOTES.md).
- Done: speakers. sherpa-onnx finds who spoke when (its own process, so the server never freezes), each line
  shows its speaker, the dashboard shows each person's talk share, and action items say who asked. A shop role-play
  with three voices came out right (docs/NOTES.md). Models: scripts/get-speaker-models.ps1.
- Done: the recorder is connected. Clips from the hardware (device rec-01) arrive over the venue Wi-Fi and show
  2 named speakers and tasks with who asked.
- Done: orders. Customer, items, quantities, prices, advance and delivery are pulled out; totals and dues are
  computed in code; Orders page at #/orders; chat tool list_orders.
- Done: name hints. `WHISPER_HOTWORDS` in `.env` lists names Whisper should expect; the shop clip now reads
  "Sangeet Textiles" and "Mohan ji".
- Done: Open in Gmail on confirmed drafts, the Ask box no longer hides Confirm, refused uploads are logged,
  and re-runs replace an upload's old title. README updated with recorder results and new screenshots.
- Recorder issue (firmware, not this repo): 30 s clips arrive with 0 bytes and get a 400, and the device
  re-sends the refused clip every 15 to 25 s. Clips up to 13 s work. See README Known gaps.
- Next: make the repo public when Debarati says yes.
- Known gaps: see the README. Also `static/app.js` is the biggest file and could split the Ask and Saved views out.
- Keys: the Vyohm key is for the app's data processing only, in `.env`.
  A second Vyohm key also works; ask which one Vyohm wants the app to use.
- Run: `.venv\Scripts\python -m app`, then `.venv\Scripts\python -m app.ingest data\mock-recordings\manifest.json`.
- Gotchas: av is pinned to 18.1.1 (see docs/NOTES.md). C: is nearly full; models stay in `models/`, the pip cache on E:.
  Windows firewall must allow port 8000 for the recorder. Failed recordings stay failed until re-queued.
