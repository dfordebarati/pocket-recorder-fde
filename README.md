# Pocket Recorder: agent and dashboard

A server and dashboard for a founder or shop owner who wears a pocket voice recorder. Clips from the recorder
become searchable transcripts with who said each line, a summary, action items with real dates and who asked
for them, shop orders with totals, and answers that link to the exact second they came from.

![A shop recording open on the dashboard: three speakers with their share of talk time, and tasks that say who asked whom](docs/evidence/shop-recording.jpg)

## The problem

A founder talks to vendors, the team and candidates all day, and a shop owner takes orders at the counter. By
evening nobody remembers who promised what, or by when, or how much a customer still owes. The recorder
captures every conversation; this app turns those clips into something the owner can act on, and it says
plainly when the recordings do not hold an answer.

## My part

This is the software (FDE) half of the Vyohm AI Pocket Recorder challenge. My teammate built the recorder
hardware. I built everything in this repo: the upload endpoint the recorder posts to, transcription,
analysis, the dashboard, the chat and the Confirm flow. The two halves meet at one address, `POST /upload`,
whose fields the brief fixes for both tracks.

## What works

| Level | What it does | How I checked it |
| --- | --- | --- |
| L1 Transcribe | Each clip becomes text lines with start times, stored in SQLite | Four spoken test meetings; the vendor call came out word for word |
| L2 Dashboard | Recordings by day, a player where any line plays from its second, search across every transcript | Clicking line 3 of the vendor call seeks to 0:14; "purchase order" finds 2 moments |
| L3 Understand | Title, summary, action items (who, what, by when), meetings with dates, people | In a call recorded Tuesday 1 Dec, "by Thursday" resolved to 3 Dec and "next Tuesday at 3 p.m." to 8 Dec 15:00 |
| L4 Ask | Answers with numbered sources, each opening the recording at that second | "When is the investor demo?" cites the team standup at 00:23 ([answers](docs/evidence/chat-answers.txt)) |
| L5 Act | The chat proposes a calendar event or an email draft; it is saved only after Confirm and never sent. A confirmed draft opens in the owner's Gmail, filled in, for them to send | A proposed follow-up call appears on the Saved page only after Confirm ([screenshot](docs/evidence/saved.jpg)) |
| Speakers | How many people talk, who said each line, each person's share of talk time, and who asked whom for each task | A shop role-play read by three different voices came out as 3 speakers, every line with the right one, and "Rekha, please cut 20 meters of the blue cotton ... by Friday evening" became Rekha's task, asked by the owner, due 4 Dec |
| Orders | Customer, items, quantity, unit price, advance and delivery day for each order said aloud, with line totals, order total and amount due worked out in code; an Orders page across all recordings | The shop role-play came out as 20 m of blue cotton at 240 (4,800) plus 3 saris at 4,500 (13,500), total 18,300, advance 5,000, due 13,300; the chat answers "How much does Sunita still owe?" with 13,300 and the moment she ordered ([screenshot](docs/evidence/orders.jpg)) |
| L6 Honest and live | "I could not find that in your recordings." when there is no source; new uploads appear without a reload | The office wifi password question returns no sources; a live upload showed in the list after 4.5 s, and a clip from the recorder was transcribed and analysed about 20 s after it arrived |

I tested with mock meetings spoken by Windows text to speech (`scripts/make-mock-recordings.ps1`) and with
clips from my teammate's recorder over the venue Wi-Fi. In a 13 s recorder clip of the two of us, the app found
2 speakers, named both, and listed one task each way with who asked for it.

## Decisions

- **The upload answers before transcription.** `POST /upload` saves the clip and returns `201` at once; a
  background worker transcribes and analyses it. The recorder never waits on the slow step, and a retry of
  the same clip (same device and start time) returns the first id instead of a duplicate.
- **Speech to text runs on the laptop.** faster-whisper `small` on the CPU is free, keeps the audio local and
  gives a start time for every line. The cost is speed: about 13 s of work per minute of audio.
- **Sources are checked by the server, not trusted.** The chat can only read the recordings through
  search tools, and the server records which transcript lines those tools returned for that question. Any
  citation outside that set is dropped, and an answer left with no source becomes the not-found sentence.
- **Dates are looked up, not counted.** The analysis prompt carries a 14-day calendar starting on the
  recording day, so "by Thursday" maps to a date in the table. The original words are kept beside the date.
- **Speakers come from the voices.** sherpa-onnx groups the audio by voice print on the CPU, so the app counts
  people without guessing from the text; the model then names a speaker only when the conversation shows the name,
  and records who asked for each task as well as who will do it.
- **The model copies numbers; the app does the sums.** Quantities and prices are stored as said, and every
  total is worked out in code, because a shop cannot bill from a model's arithmetic. A missing price leaves the
  total blank instead of showing a partial sum.
- **Whisper gets a list of names to expect.** `WHISPER_HOTWORDS` in `.env` holds the names of the people and
  the shop. With it, "Moenji" became "Mohan ji" and "Sunghee" became "Sangeet Textiles" on the shop recording.
  Hints only raise the odds of a spelling: my teammate's name still came out as "Shomodeep".
- **Nothing is sent by the app.** Calendar events and email drafts are stored as proposals and become saved
  only through the Confirm button. The app has no mail-sending code, and a test checks the source for it. A
  confirmed draft has an Open in Gmail button that fills in Gmail's compose window; the owner presses Send.

More choices and the options I passed on are in [DECISIONS.md](DECISIONS.md).

## Proof

- Transcription: 37.3 s of audio in 8.6 s and 22.3 s in 4.1 s on a laptop CPU ([notes](docs/NOTES.md)).
- Analysis: 4.1 s to 9.6 s per recording. Chat answers: 4.9 s to 12.1 s.
- Live upload: a clip posted with curl was in the dashboard list after 4.5 s and transcribed by 7.5 s, with
  no page reload.
- Every recording failed right after transcription started until I traced it to PyAV 19 removing an argument
  faster-whisper passes; pinning `av==18.1.1` made all four clips transcribe.
- A follow-up chat question once "corrected" citations that were right, because earlier answers went back to
  the model with their [1] [2] marks. Stripping the marks from the history fixed it, and a test now covers it.
- Speaker detection froze the whole server, uploads included, for 27 s on a 58 s clip, because the library
  holds Python's global lock. Running it as its own process brought the slowest API answer during processing
  down to 0.46 s.
- The recorder's first uploads got a 422 because its audio part had no filename. The server now accepts that
  part and stores the exact bytes; a test compares them byte for byte.
- When recorder clips stopped arriving, the server's new refusal log showed why: 30 s clips came with 0 bytes
  of audio (details under Known gaps).

## Run it locally

Windows PowerShell, Python 3.12, from the repo root:

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File scripts\get-speaker-models.ps1   # speaker models, about 32 MB
copy .env.example .env        # then set ANTHROPIC_API_KEY
powershell -ExecutionPolicy Bypass -File scripts\make-mock-recordings.ps1
.venv\Scripts\python -m app.ingest data\mock-recordings\manifest.json
.venv\Scripts\python -m app   # dashboard on http://localhost:8000
```

The first clip downloads the Whisper model into `models/`. Without an API key the app still transcribes and
searches; summaries and the chat need the key. Tests: `.venv\Scripts\python -m pytest` (they never call the
model or load Whisper).

Send a clip the way the recorder does:

```
curl.exe -F "audio=@data/mock-recordings/clip.wav" -F "device_id=rec-01" -F "recorded_at=2026-12-05T14:32:10+05:30" -F "duration_ms=7700" -F "battery_pct=" http://localhost:8000/upload
```

It answers `201` with `{"id": "rec-01_2026-12-05T14-32-10", "status": "saved"}`. A missing file, a time
without a zone or a bad device id get `400` with the field named.

## Known gaps

- Real voices were tested only in short clips of two people in a quiet room. A noisy shop, accents and people
  talking over each other are untested.
- Speaker detection was tuned on text-to-speech voices (a same-speaker cut-off of 0.4); real voices in a noisy
  shop may need a different value. A speaker gets a name only when the conversation says it.
- Recorder clips of 30 s arrived with 0 bytes of audio and were refused with a 400. Clips up to 13 s (430 KB)
  worked all day. The likely cause is the recorder holding the whole clip in memory before sending it, so
  the fix belongs in its firmware. The recorder also re-sent the refused clip every 15 to 25 s, which kept
  newer clips waiting behind it.
- The server has no login and the upload is plain HTTP with no device token: anyone on the same network can
  post a clip, play audio or press Confirm.
- A retry of the same device and start time keeps the first file, even if the second one differs.
- The recording id uses the local start time without its zone (the brief's format), so one device recording
  at the same local time in two zones would collide.
- Events stay in this app and reach no real calendar. A draft reaches Gmail only when the owner opens it there.
- One worker handles clips one at a time, so a burst of uploads queues up.

## Next

With one more day: change the recorder's firmware to send each clip in 4 KB pieces from storage and to drop a
clip the server refuses with a 400, so long clips work and one bad clip cannot block the rest. Then record real
shop audio to tune speaker detection and to learn the wearer's own voice, so "I will" always maps to the right
person; then HTTPS and a per-device token on the upload.

## Stack

Python 3.12, FastAPI, SQLite with FTS5, faster-whisper, sherpa-onnx for speakers, the Claude API, and plain HTML,
CSS and JavaScript.
