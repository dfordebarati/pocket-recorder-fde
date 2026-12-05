"""Background worker: takes queued recordings one at a time, transcribes them and stores the segments.
It runs in a thread beside the web server, so uploads answer at once and the dashboard sees progress."""

import logging
import threading
import time

from app import config, db, transcribe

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
        recording_id = _claim_next()
        if recording_id is None:
            stop.wait(POLL_SECONDS)
            continue
        _process(recording_id)


def _requeue_interrupted() -> None:
    # A restart can cut a job off half way; those go back in the queue.
    with db.connect() as conn:
        conn.execute("UPDATE recordings SET status = 'queued' "
                     "WHERE status IN ('transcribing', 'analysing')")


def _claim_next() -> str | None:
    with db.connect() as conn:
        row = conn.execute("SELECT id FROM recordings WHERE status = 'queued' "
                           "ORDER BY recorded_at_utc LIMIT 1").fetchone()
        if row is None:
            return None
        conn.execute("UPDATE recordings SET status = 'transcribing', error = NULL WHERE id = ?",
                     (row["id"],))
        return row["id"]


def _process(recording_id: str) -> None:
    try:
        with db.connect() as conn:
            audio_file = conn.execute("SELECT audio_file FROM recordings WHERE id = ?",
                                      (recording_id,)).fetchone()["audio_file"]
        started = time.perf_counter()
        segments, duration_ms = transcribe.transcribe(config.AUDIO_DIR / audio_file)
        seconds = time.perf_counter() - started
        with db.connect() as conn:
            conn.execute("DELETE FROM segments WHERE recording_id = ?", (recording_id,))
            conn.executemany(
                "INSERT INTO segments (recording_id, start_ms, end_ms, text) VALUES (?, ?, ?, ?)",
                [(recording_id, s.start_ms, s.end_ms, s.text) for s in segments],
            )
            conn.execute("UPDATE recordings SET status = 'ready', "
                         "duration_ms = COALESCE(duration_ms, ?) WHERE id = ?",
                         (duration_ms, recording_id))
        log.info("transcribed %s: %d segments, %.1f s of audio in %.1f s",
                 recording_id, len(segments), duration_ms / 1000, seconds)
    except Exception as error:  # noqa: BLE001  one bad file must not stop the worker; the error is shown on the dashboard
        log.exception("failed %s", recording_id)
        with db.connect() as conn:
            conn.execute("UPDATE recordings SET status = 'failed', error = ? WHERE id = ?",
                         (str(error) or type(error).__name__, recording_id))
