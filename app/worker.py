"""Background worker: takes queued recordings one at a time, transcribes them, then has them analysed.
It runs in a thread beside the web server, so uploads answer at once and the dashboard sees progress."""

import logging
import threading
import time

from app import analyse, config, db, diarize, llm, transcribe

POLL_SECONDS = 2
log = logging.getLogger("worker")


def start() -> threading.Event:
    """Starts the worker thread. Setting the returned event stops it."""
    stop = threading.Event()
    threading.Thread(target=_run, args=(stop,), name="worker", daemon=True).start()
    return stop


def _run(stop: threading.Event) -> None:
    _requeue_interrupted()
    while not stop.is_set():
        job = _claim_next()
        if job is None:
            stop.wait(POLL_SECONDS)
            continue
        recording_id, needs_transcript = job
        if needs_transcript:
            _process(recording_id)
        else:
            _analyse(recording_id)


def _requeue_interrupted() -> None:
    # A restart can cut a job off half way; those go back in the queue.
    with db.connect() as conn:
        conn.execute("UPDATE recordings SET status = 'queued' WHERE status = 'transcribing'")
        conn.execute("UPDATE recordings SET status = 'ready' WHERE status = 'analysing'")


def _claim_next() -> tuple[str, bool] | None:
    """The oldest queued clip first. When none is waiting, a transcribed clip that was never analysed
    (for example, transcribed before a key was set) gets its analysis."""
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM recordings WHERE status = 'queued' "
                           "ORDER BY recorded_at_utc LIMIT 1").fetchone()
        if row is not None:
            conn.execute("UPDATE recordings SET status = 'transcribing', error = NULL WHERE id = ?",
                         (row["id"],))
            return row["id"], True
        if not config.LLM_ENABLED:
            return None
        row = conn.execute("SELECT id FROM recordings WHERE status = 'ready' AND summary IS NULL "
                           "AND error IS NULL ORDER BY recorded_at_utc LIMIT 1").fetchone()
        if row is None:
            return None
        conn.execute("UPDATE recordings SET status = 'analysing' WHERE id = ?", (row["id"],))
        return row["id"], False


def _speaker_turns(recording_id: str, path) -> list[diarize.Turn]:
    """Speakers add to the transcript; without the models, or if detection fails, the transcript still stands."""
    if not diarize.available():
        return []
    try:
        return diarize.turns_in_own_process(path)
    except Exception:  # noqa: BLE001  a speaker failure must not throw away a good transcript
        log.exception("speaker detection failed for %s", recording_id)
        return []


def _process(recording_id: str) -> None:
    try:
        with db.connect() as conn:
            audio_file = conn.execute("SELECT audio_file FROM recordings WHERE id = ?",
                                      (recording_id,)).fetchone()["audio_file"]
        path = config.AUDIO_DIR / audio_file
        started = time.perf_counter()
        segments, duration_ms = transcribe.transcribe(path)
        speaker_turns = _speaker_turns(recording_id, path)
        seconds = time.perf_counter() - started
        with db.connect() as conn:
            conn.execute("DELETE FROM segments WHERE recording_id = ?", (recording_id,))
            conn.executemany(
                "INSERT INTO segments (recording_id, start_ms, end_ms, text, speaker) VALUES (?, ?, ?, ?, ?)",
                [(recording_id, s.start_ms, s.end_ms, s.text, diarize.speaker_for(s.start_ms, s.end_ms, speaker_turns))
                 for s in segments],
            )
            conn.execute("DELETE FROM speakers WHERE recording_id = ?", (recording_id,))
            conn.executemany("INSERT INTO speakers (recording_id, speaker, talk_ms) VALUES (?, ?, ?)",
                             [(recording_id, speaker, ms) for speaker, ms in sorted(diarize.talk_time(speaker_turns).items())])
            conn.execute("UPDATE recordings SET status = ?, duration_ms = COALESCE(duration_ms, ?) WHERE id = ?",
                         ("analysing" if config.LLM_ENABLED else "ready", duration_ms, recording_id))
        log.info("transcribed %s: %d segments, %.1f s of audio in %.1f s",
                 recording_id, len(segments), duration_ms / 1000, seconds)
    except Exception as error:  # noqa: BLE001  one bad file must not stop the worker; the error is shown on the dashboard
        log.exception("failed %s", recording_id)
        with db.connect() as conn:
            conn.execute("UPDATE recordings SET status = 'failed', error = ? WHERE id = ?",
                         (_shown(error), recording_id))
        return
    if config.LLM_ENABLED:
        _analyse(recording_id)


def _analyse(recording_id: str) -> None:
    # A failed analysis keeps the transcript usable: the clip is ready and the reason is shown beside it.
    started = time.perf_counter()
    try:
        analyse.analyse(recording_id)
        error = None
        log.info("analysed %s in %.1f s", recording_id, time.perf_counter() - started)
    except llm.LLMError as failure:
        error = f"Analysis failed: {failure}"
        log.warning("analysis failed %s: %s", recording_id, failure)
    except Exception as failure:  # noqa: BLE001  same reason as in _process
        error = f"Analysis failed: {failure}"
        log.exception("analysis failed %s", recording_id)
    with db.connect() as conn:
        conn.execute("UPDATE recordings SET status = 'ready', error = ? WHERE id = ?", (error, recording_id))


def _shown(error: Exception) -> str:
    # The dashboard shows this text, so the laptop's folder names are taken out of it.
    return (str(error) or type(error).__name__).replace(str(config.AUDIO_DIR), "audio")
