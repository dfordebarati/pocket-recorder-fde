"""POST /upload, the hand-off contract with the recorder. It stores the clip and answers 201 at once;
the worker transcribes it afterwards, so the recorder never waits on speech to text."""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import db, recordings

router = APIRouter()

TextField = Annotated[str | None, Form()]


@router.post("/upload", status_code=201)
def upload(
    audio: Annotated[UploadFile | None, File()] = None,
    device_id: TextField = None,
    recorded_at: TextField = None,
    duration_ms: TextField = None,
    battery_pct: TextField = None,
) -> dict[str, str]:
    # Every field is optional here so a broken request gets a 400 that names the field,
    # instead of FastAPI's generic 422.
    if audio is None:
        raise HTTPException(400, "missing 'audio' file")
    try:
        clip = recordings.parse_clip(device_id, recorded_at, duration_ms, battery_pct)
        with db.connect() as conn:
            recordings.save(conn, clip, audio.file, audio.filename, source="upload")
    except recordings.InvalidClip as problem:
        raise HTTPException(400, str(problem)) from None
    return {"id": clip.id, "status": "saved"}
