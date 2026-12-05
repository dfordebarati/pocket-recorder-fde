"""JSON API for the dashboard: the recording list, one recording with its transcript, its audio file,
and full-text search across every transcript."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app import config, db, search

router = APIRouter(prefix="/api")

LIST_COLUMNS = "id, device_id, recorded_at, duration_ms, battery_pct, source, title, status, error"


@router.get("/recordings")
def list_recordings() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(f"SELECT {LIST_COLUMNS} FROM recordings "
                            "ORDER BY recorded_at_utc DESC").fetchall()
    return [dict(row) for row in rows]


@router.get("/recordings/{recording_id}")
def get_recording(recording_id: str) -> dict:
    with db.connect() as conn:
        row = conn.execute(f"SELECT {LIST_COLUMNS}, summary FROM recordings WHERE id = ?",
                           (recording_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "recording not found")
        segments = conn.execute("SELECT id, start_ms, end_ms, text FROM segments "
                                "WHERE recording_id = ? ORDER BY start_ms", (recording_id,)).fetchall()
    return {**dict(row), "segments": [dict(segment) for segment in segments]}


@router.get("/recordings/{recording_id}/audio")
def get_audio(recording_id: str) -> FileResponse:
    with db.connect() as conn:
        row = conn.execute("SELECT audio_file FROM recordings WHERE id = ?",
                           (recording_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "recording not found")
    return FileResponse(config.AUDIO_DIR / row["audio_file"])


@router.get("/search")
def search_transcripts(q: str = "") -> dict:
    with db.connect() as conn:
        hits = search.search(conn, q, limit=50)
    return {"query": q, "hits": hits}
