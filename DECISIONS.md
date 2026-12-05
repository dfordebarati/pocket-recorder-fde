# Decisions

One line per real choice: what, why, what was rejected.

- Python + FastAPI over Node: the brief suggests it and faster-whisper runs natively in Python, so one process serves upload, worker and dashboard. Rejected Next.js: speech to text in Node needs a second runtime or a hosted service.
- SQLite + FTS5 over Postgres or a vector store: one file, no server, ranked keyword search built in. The corpus is a handful of meetings.
- faster-whisper small, int8, on CPU over hosted speech APIs: free, local, returns segment timestamps, and the audio never leaves the laptop. Base is the fallback if small is too slow.
- `POST /upload` saves the file and answers 201 at once; a background worker transcribes afterwards, so the recorder never waits on Whisper.
- The same device_id + recorded_at uploaded twice returns the first id and stores nothing new, so a recorder retry cannot create duplicates.
- Dashboard as static HTML, CSS and vanilla JS over a JSON API, polled every few seconds: no build step, and new uploads appear without a reload. Rejected Pico.css: it looks like a template.
- Agent proposals (calendar event, email draft) are stored with status proposed and only become real after Confirm.
- Recording id is device_id plus the local start time with ':' turned into '-' and no offset (`rec-01_2026-11-05T14-32-10`), exactly the contract's example.
- `recorded_at` without a time zone gets 400: a guessed zone could move a meeting by hours. `device_id` must match `[A-Za-z0-9._-]{1,64}` because it becomes part of a file name.
- Empty `battery_pct` is stored as NULL; a missing `duration_ms` is measured from the audio by the worker.
- Search is an FTS5 external-content table over segments, kept in step by triggers, with porter stemming so "promised" finds "promise".
- One worker thread polls every 2 s. Status runs queued, transcribing, analysing, then ready, or failed with the error saved. Jobs cut off by a restart go back to queued.
- Relative dates: the analysis prompt carries a 14-day calendar starting at `recorded_at`, so "by Thursday" is a lookup, not date arithmetic. The original phrase is kept next to the resolved date.
- Citations: tool results carry segment ids and the model cites those ids. The server drops any id not returned in that turn, and an answer left with no valid source is shown as not found in the recordings.
- Agent tools: search_transcripts, get_recording, list_action_items, list_schedule (meetings mentioned plus confirmed events), create_calendar_event and draft_email. The last two only create proposed rows.
- Tests point config at a temp folder per test, never start the worker and never call the model.
- LLM: Claude through the API key Vyohm provided for the day, so answers do not depend on a free tier's rate limits. Only `app/llm.py` knows the provider; Gemini with my own key is the fallback.
- Dashboard routes live in the URL hash (`#/r/<id>?t=<ms>`, `#/search?q=`), so a citation is a plain link that opens the recording at that second. Times are read from the stored string with its zone, so a 10:05 meeting in Kolkata shows 10:05 on any laptop.
- Model: claude-opus-5-5 at medium effort, set by LLM_MODEL in .env. A recording is a few hundred words, so a call costs little and the stronger model resolves dates and owners more reliably.
- Analysis uses structured output into Pydantic models, so the reply always parses. The server still checks every segment id against the recording and every date and time against a pattern, and stores null for anything that fails.
- A failed analysis leaves the clip ready with the reason shown; the transcript and search keep working. Without a key the app transcribes and searches only.
- Refusals: requests opt into the API's server-side fallback (`fallbacks: "default"`), and a refusal that survives it is reported as an analysis failure.
- A title from the sample file name is kept; the model's title fills in only for recorder uploads, which arrive without one.
- Chat runs its own tool loop on the Messages API (`llm.run_tools`) instead of a hosted agent service: the data is a SQLite file on this laptop, the tools are five SQL queries, and the loop has to record which segment ids each question's tools returned so citations can be checked.
- Chat history is sent back as plain question and answer text, at most six turns, so each question stays cheap and no earlier tool output can be cited again.
- The chat's final reply is JSON (found, answer, segment_ids) through structured output, so the server never has to guess where the sources are.
- The model is told the transcripts have no speaker labels, so it says who spoke only when the transcript shows it instead of assuming the founder's name.
- Proposals keep their own status (proposed, confirmed, cancelled). Confirm moves only proposed to confirmed; Cancel works on either. The Saved page shows what waits and what was kept; cancelled items disappear.
- Events and drafts stay inside this app. Sending to a real calendar or mailbox needs the owner's account, so the brief's "never send" rule is kept by having no sending code at all; a test checks the source for it.
- An event without an end time gets 30 minutes. Bad dates or times are refused back to the model, which then corrects them or asks.
- Earlier chat answers go back to the model without their [1] [2] numbers, because it read them as segment ids and tried to correct citations that were already right.
- Audio files are named by the recording id plus a random tail, because Windows treats names that differ only in letter case as one file.
- Uploads are copied in 1 MB chunks and refused the moment they pass 50 MB, so an oversized body is never written in full.
- Each model call times out after 60 s with two retries, so one stuck request cannot hold the worker's queue for the SDK's default 10 minutes.
