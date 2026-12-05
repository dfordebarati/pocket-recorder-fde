"""Turns an incoming clip into a stored recording. POST /upload and the sample importer both come
through here, so a clip from the recorder and a clip from the manifest follow exactly the same rules."""

import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from app import config

DEVICE_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac"}
MAX_DURATION_MS = 24 * 60 * 60 * 1000  # one day; anything longer is a broken value, not a recording
MIN_YEAR, MAX_YEAR = 2000, 2100
CHUNK_BYTES = 1024 * 1024


class InvalidClip(ValueError):
    """A field breaks the upload contract. The message names the field and the rule."""


@dataclass(frozen=True)
class Clip:
    device_id: str
    recorded_at: datetime
    duration_ms: int | None
    battery_pct: int | None

    @property
    def id(self) -> str:
        # Same shape as the contract's example: rec-01_2026-11-05T14-32-10 (local start time, no offset).
        return f"{self.device_id}_{self.recorded_at.strftime('%Y-%m-%dT%H-%M-%S')}"


def parse_clip(device_id: str | None, recorded_at: str | None,
               duration_ms: str | None, battery_pct: str | None) -> Clip:
    device_id = (device_id or "").strip()
    # device_id becomes part of a file name, so it may not contain path characters.
    if not DEVICE_ID_PATTERN.fullmatch(device_id):
        raise InvalidClip("device_id is required: 1 to 64 letters, digits, '.', '_' or '-'")
    return Clip(
        device_id=device_id,
        recorded_at=_parse_start_time(recorded_at),
        duration_ms=_parse_whole_number("duration_ms", duration_ms, high=MAX_DURATION_MS),
        battery_pct=_parse_whole_number("battery_pct", battery_pct, high=100),
    )


def save(conn: sqlite3.Connection, clip: Clip, audio: BinaryIO, filename: str | None,
         source: str, title: str | None = None) -> bool:
    """Stores the clip once. Returns False when this device and start time are already stored,
    which is what a recorder retry looks like."""
    if conn.execute("SELECT 1 FROM recordings WHERE id = ?", (clip.id,)).fetchone():
        return False
    suffix = Path(filename or "").suffix.lower()
    # A random tail keeps two ids that differ only in letter case from sharing one file on Windows.
    audio_file = f"{clip.id}_{secrets.token_hex(4)}{suffix if suffix in AUDIO_SUFFIXES else '.wav'}"
    path = config.AUDIO_DIR / audio_file
    size = _write_capped(audio, path)
    if size == 0:
        path.unlink()
        raise InvalidClip("audio must be between 1 byte and 50 MB")
    try:
        conn.execute(
            """INSERT INTO recordings (id, device_id, recorded_at, recorded_at_utc, duration_ms,
                                       battery_pct, audio_file, source, title)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (clip.id, clip.device_id, clip.recorded_at.isoformat(), utc_text(clip.recorded_at),
             clip.duration_ms, clip.battery_pct, audio_file, source, title),
        )
    except sqlite3.IntegrityError:
        path.unlink(missing_ok=True)
        return False  # the same clip arrived twice at the same moment; the first one won
    except BaseException:
        path.unlink(missing_ok=True)  # no row points at the file, so it would never be cleaned up
        raise
    return True


def _write_capped(audio: BinaryIO, path: Path) -> int:
    """Copies the upload in chunks and stops as soon as it passes the size cap, so an oversized body
    is never written in full."""
    size = 0
    with path.open("wb") as out:
        while chunk := audio.read(CHUNK_BYTES):
            size += len(chunk)
            if size > config.MAX_AUDIO_BYTES:
                out.close()
                path.unlink()
                raise InvalidClip("audio must be between 1 byte and 50 MB")
            out.write(chunk)
    return size


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_start_time(value: str | None) -> datetime:
    try:
        parsed = datetime.fromisoformat((value or "").strip())
    except ValueError:
        raise InvalidClip("recorded_at must be ISO 8601, like 2026-11-05T14:32:10+05:30") from None
    # Without a zone the start time is ambiguous by hours, so it is rejected rather than guessed.
    if parsed.tzinfo is None:
        raise InvalidClip("recorded_at needs a time zone, like 2026-11-05T14:32:10+05:30")
    # Far-off years overflow when converted to UTC; no recorder clip is older than 2000.
    if not MIN_YEAR <= parsed.year <= MAX_YEAR:
        raise InvalidClip(f"recorded_at must be between {MIN_YEAR} and {MAX_YEAR}")
    return parsed.replace(microsecond=0)


def _parse_whole_number(name: str, value: str | None, high: int | None) -> int | None:
    # Empty means "not given": the contract leaves battery_pct empty on USB power.
    if value is None or str(value).strip() == "":
        return None
    try:
        number = round(float(value))
    except (ValueError, OverflowError):
        raise InvalidClip(f"{name} must be a number") from None
    if number < 0 or (high is not None and number > high):
        raise InvalidClip(f"{name} is out of range")
    return number
