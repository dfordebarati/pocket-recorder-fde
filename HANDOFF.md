# Handoff

- Goal: see PLAN.md. Track: FDE (software). A teammate builds the recorder. Demo 16:15.
- Done: repo pushed to a private GitHub repo (make it public in the final check). `.venv` installed (fastapi 0.165.1, uvicorn 0.55.0, faster-whisper 1.2.1, pytest 9.2.0). Whisper `small` downloaded to `models/` (461 MB).
- Next: slice 1 (L1 + upload), following the design lines in DECISIONS.md. First confirm SQLite FTS5 works on this Python.
- Session auth: VS Code user settings carry ANTHROPIC_API_KEY in `claudeCode.environmentVariables`. Check the shell sees `$env:ANTHROPIC_API_KEY` before building. The terminal `claude` (2.1.251) is too old for Opus 5.5; use the VS Code panel. Remove that setting after the day.
- LLM in the app: Claude, key in `.env` as ANTHROPIC_API_KEY. Read the claude-api skill before slice 3.
- Test audio: no sample recordings yet. Make spoken mock meetings with Windows TTS (voices David, Zira, Hazel; 16 kHz, 16-bit, mono) into `data/mock-recordings/` with a manifest in the brief's shape.
- Gotchas: C: is nearly full (16 GB), so the pip cache lives on E: and models stay in the project (HF_HOME=models/hf). Windows firewall must allow port 8000 for the recorder.
