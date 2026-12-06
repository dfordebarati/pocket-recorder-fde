# Plan

**Goal:** turn mock meeting recordings into searchable transcripts, summaries, action items and
schedules, with an agent that answers with sources and acts only after a Confirm.

**MUST:** L1 transcripts with segment times in SQLite · L2 dashboard (by day, transcript with audio,
search) · L3 summary, action items (who, what, by when), meetings and dates, people · L4 chat that cites
recording and time · L6 `POST /upload` exactly per the contract, live on the dashboard within a minute,
and a plain "not in the recordings" when there is no answer.
**SHOULD:** L5 calendar event and email draft, saved only after Confirm · teammate's recorder posting here.
**COULD:** two dashboard looks to choose from · mark action items done · retry a failed job.

**Stack:** Python 3.12 + FastAPI (brief suggests it, faster-whisper is Python, one process) · SQLite +
FTS5 (one file, ranked search built in) · faster-whisper small, int8, CPU (local, free, segment times) ·
LLM behind `app/llm.py` only (provider in DECISIONS.md) · static HTML, CSS and JS dashboard (no build step).

**Data:** recordings(id, device_id, recorded_at, duration_ms, battery_pct, title, summary, status, error) ·
segments(id, recording_id, start_ms, end_ms, text) + segments_fts · action_items(owner, task, due_phrase,
due_date, said_at_ms, done) · meetings(what, date_phrase, date, time, said_at_ms) · people(name, role) ·
calendar_events and email_drafts, each with status proposed, confirmed or cancelled.

**Slices** (times assume a 16:15 demo; shift once confirmed)
1. 13:00 L1 + upload (done 13:25). Accept: every sample has segments; the brief's curl gets 201, a repeat gets the same id, no audio gets 400.
2. 13:40 L2 dashboard (done 13:40). Accept: list by day, clicking a line seeks the audio, search finds a phrase, a new upload appears without reload.
3. 14:15 L3 insights (done 13:50). Accept: each recording shows summary, action items with phrase and resolved date, meetings, people.
4. 14:45 L4 + honesty (done 13:52). Accept: a sample question gets "Title · date · at mm:ss"; a question with no answer says so.
5. 15:20 L5 (done 13:56). Accept: event and draft are saved only after Confirm; the code has no way to send mail.
6. 15:45 README, evidence, final check (README and review done 14:35), teammate's recorder posting to this server.

**Risks:** Whisper download and CPU speed (measure in slice 1, fall back to base) · LLM permission or
quota (settle before slice 3) · sample files not here yet (spoken test clips until then) · Windows
firewall blocking port 8000 for the recorder.
- Speakers and who asked whom: done 16:26 (after the checkpoint feedback asked for more than transcripts).
- Orders with totals in code, Orders page, chat knows speakers and orders: done 16:40.
- Name hints for Whisper from `.env`: done 16:55.
- Gmail link, Ask box fix, upload refusal log, title re-run fix, README with recorder results: done 6 Dec.
