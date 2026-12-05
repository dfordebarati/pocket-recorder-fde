"""POST /upload, the hand-off contract with the recorder. It stores the clip and answers 201 at once;
the worker transcribes it afterwards, so the recorder never waits on speech to text."""

import io
import logging
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app import db, recordings

router = APIRouter()
log = logging.getLogger("upload")

TextField = Annotated[str | None, Form()]


@router.post("/upload", status_code=201)
def upload(
    audio: Annotated[UploadFile | str | None, File()] = None,
    device_id: TextField = None,
    recorded_at: TextField = None,
    duration_ms: TextField = None,
    battery_pct: TextField = None,
) -> dict[str, str]:
    # Every field is optional here so a broken request gets a 400 that names the field,
    # instead of FastAPI's generic 422.
    if not audio:
        log.warning("refused upload from %s: no audio part", device_id)
        raise HTTPException(400, "missing 'audio' file")
    if isinstance(audio, str):
        stream, filename = io.BytesIO(_part_bytes(audio)), None
    else:
        stream, filename = audio.file, audio.filename
    try:
        clip = recordings.parse_clip(device_id, recorded_at, duration_ms, battery_pct)
        with db.connect() as conn:
            recordings.save(conn, clip, stream, filename, source="upload")
    except recordings.InvalidClip as problem:
        # Logged so a refused clip from the recorder can be diagnosed from the server window.
        log.warning("refused upload from %s (recorded_at=%r, duration_ms=%r): %s",
                    device_id, recorded_at, duration_ms, problem)
        raise HTTPException(400, str(problem)) from None
    return {"id": clip.id, "status": "saved"}


def _part_bytes(text: str) -> bytes:
    """An audio part sent without filename= reaches us as text. Starlette decodes it as UTF-8 when the bytes
    allow, otherwise as Latin-1. The brief's 16 kHz WAV header holds a lone 0x80 byte, which is never valid
    UTF-8, so Latin-1 is used and encoding back to it gives the exact bytes."""
    try:
        return text.encode("latin-1")
    except UnicodeEncodeError:
        return text.encode("utf-8")
