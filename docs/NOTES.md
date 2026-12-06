# Notes

## Measured
- Speech to text, faster-whisper `small` int8 on this laptop's CPU: 37.3 s of audio in 8.6 s, 22.3 s in 4.1 s,
  7.7 s in 2.1 s. About 13 s of work per minute of audio, so a 30 s clip from the recorder is ready in under 10 s.
  The first clip after a start also pays the model load (42.6 s of audio took 9.7 s).
- Analysis with claude-opus-5-5 at medium effort: six recordings took 4.1 s to 9.6 s each. Checked by hand against the
  transcripts: in the vendor call "by Thursday" became Thursday 3 December and "next Tuesday at 3 p.m." became
  8 December at 15:00, both correct for a recording made on Tuesday 1 December.
- Chat: answers took 4.9 s to 12.1 s (docs/evidence/chat-answers.txt). A question the recordings cannot answer
  ("office wifi password") returned the not-found sentence with no sources.

## Problems
- **Every recording failed right after transcription started.**
  Symptom: worker log `TypeError: open() got an unexpected keyword argument 'metadata_errors'`.
  Suspected cause: faster-whisper 1.2.1 calls `av.open(..., metadata_errors="ignore")` and pip installed the newest PyAV, 19.0.2.
  Test: installed PyAV versions from newest down and opened a WAV with that argument; 18.1.1 accepts it.
  Fix: pinned `av==18.1.1` in requirements.txt with the reason next to it, re-queued the four clips, all four transcribed.
- **Importing the manifest failed with "Unexpected UTF-8 BOM".**
  Cause: Windows PowerShell writes UTF-8 files with an invisible marker at the start. A manifest made on Windows can have it.
  Fix: read the manifest as `utf-8-sig`, which accepts files with or without the marker.
- **The dashboard kept showing the old version after a restart.**
  Cause: Chrome reused its cached `app.js` without asking the server.
  Fix: the server sends `Cache-Control: no-cache` for `/` and `/static/`, so the browser checks for a newer file every load.
- **Action items without a timestamp were listed first.**
  Cause: SQLite sorts NULL before every number. Found by the analysis test.
  Fix: order by `said_at_ms IS NULL` first.
- **The chat said "you (Ananya)" when asked "what did I promise Ravi".**
  Cause: nothing told the model that the founder's name is unknown, so it took the speaker Ravi greeted to be the user.
  Fix: one line in the chat instructions; the same question now answers that Ravi addressed Ananya and it cannot tell if that was the user.
- **The second chat question apologised for citations in the first answer.**
  Cause: the earlier answer went back to the model with its renumbered [1] [2] marks, which it took to be segment ids.
  Fix: strip citation marks from history before sending it; a test covers it.
- **Both nav buttons showed as selected.**
  Cause: the base `.pill` rule sits later in the stylesheet and overrode the nav colour.
  Fix: a more specific selector, `.pill.nav-link`.
- **A fresh-eyes review found inputs that crashed the upload with a 500.**
  An oversized `duration_ms`, a year like 0001 (overflows when converted to UTC), and an event id too big for
  SQLite. Fix: range checks that answer 400 or 404, with tests for each.
  The same review found that two device ids differing only in letter case wrote one audio file on Windows,
  that an oversized upload was written in full before being refused, and that failure messages showed the
  laptop's folder path. Fix: a random tail on audio file names, a capped streaming copy, and the folder
  removed from shown errors.
- **A chat answer cited a recording for details the user had given.**
  It put the source mark after "Monday at 11:00" although the recording only said "call the bank on Monday".
  Fix: one rule in the chat instructions; the same question now cites only what the recording says.
- **The dashboard and uploads froze for 27 s while speakers were detected.**
  Measured with a ticking thread: sherpa-onnx's process() held Python's global lock for the whole 58 s clip.
  Fix: run it as its own process (`python -m app.diarize <file>`); the slowest API answer while a clip was
  processed then was 0.46 s.
- **Two women's voices counted as one speaker.**
  With sherpa-onnx's default cut-off of 0.5 the shop recording had 2 speakers instead of 3. A cut-off of 0.4 gave
  the right count on all five recordings (2, 3, 2, 1 and 3).
- **An upload whose audio part had no filename got a 422 and the whole file echoed back.**
  Found by sending the clip with `curl -F "audio=<clip.wav"`, the way hand-written firmware might. The recorder
  treats anything but 201 as a reason to retry, so it would have retried forever. Fix: accept that part as
  text and turn it back into the exact bytes; a test checks the stored file matches byte for byte.

- **Recorder clips stopped arriving during the demo.**
  The server log showed only `400 Bad Request` from the recorder's address, so I added a log line with the
  reason. It read "audio must be between 1 byte and 50 MB" for a clip with duration_ms 30000: the audio part
  arrived empty. Every clip up to 13 s (430 KB) had worked. Suspected cause: the recorder builds the whole
  clip in memory and runs out at about 960 KB. Not fixed here; it needs a firmware change (send in pieces).
  The device re-sent that clip every 15 to 25 s, so newer clips waited behind it.
- **A re-run kept an old title.**
  After name hints the transcript said "wiring photo", but the title stayed "Firing photo and dashboard link",
  because the title was only written when empty (to keep sample file names). Fix: only samples keep their
  title; a test re-runs an upload and checks the new title.

## Known gaps
- Sample recordings from Vyohm never arrived; tests use spoken mock meetings made by
  `scripts/make-mock-recordings.ps1` (Windows text to speech) and short clips from the recorder.
- Speaker names come only from the conversation, so a speaker who is never named stays "Speaker 2".
