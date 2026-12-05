# Notes

## Measured
- Speech to text, faster-whisper `small` int8 on this laptop's CPU: 37.3 s of audio in 8.6 s, 22.3 s in 4.1 s,
  7.7 s in 2.1 s. About 13 s of work per minute of audio, so a 30 s clip from the recorder is ready in under 10 s.
  The first clip after a start also pays the model load (42.6 s of audio took 9.7 s).

## Problems
- **Every recording failed right after transcription started.**
  Symptom: worker log `TypeError: open() got an unexpected keyword argument 'metadata_errors'`.
  Suspected cause: faster-whisper 1.2.1 calls `av.open(..., metadata_errors="ignore")` and pip installed the newest PyAV, 19.0.2.
  Test: installed PyAV versions from newest down and opened a WAV with that argument; 18.1.1 accepts it.
  Fix: pinned `av==18.1.1` in requirements.txt with the reason next to it, re-queued the four clips, all four transcribed.
- **Importing the manifest failed with "Unexpected UTF-8 BOM".**
  Cause: Windows PowerShell writes UTF-8 files with an invisible marker at the start. A manifest made on Windows can have it.
  Fix: read the manifest as `utf-8-sig`, which accepts files with or without the marker.

## Known gaps
- Sample recordings from Vyohm are not in the repo yet; tests so far use spoken mock meetings made by
  `scripts/make-mock-recordings.ps1` (Windows text to speech, no real voices).
