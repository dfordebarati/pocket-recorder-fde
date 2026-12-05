"""Calendar events and email drafts the agent proposes. A proposal is stored as 'proposed' and becomes real only
when the user presses Confirm. Nothing here sends mail or touches an outside calendar; drafts stay in this database."""

import re
import sqlite3
from datetime import datetime, timedelta

DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
DEFAULT_MINUTES = 30
MAX_ROW_ID = 2**63 - 1
KINDS = {"events": "calendar_events", "drafts": "email_drafts"}
# Which status a button may move a row to, from which status.
MOVES = {"confirm": ("proposed", "confirmed"), "cancel": (None, "cancelled")}


class ActionError(ValueError):
    """A proposal or a button press that cannot be carried out. The message explains why."""


def propose_event(conn: sqlite3.Connection, *, title: str, date: str, start_time: str, end_time: str | None,
                  attendees: list[str], source_recording_id: str | None) -> dict:
    if not title.strip():
        raise ActionError("title is empty")
    if not DATE_PATTERN.match(date) or not TIME_PATTERN.match(start_time):
        raise ActionError("date must be YYYY-MM-DD and start_time HH:MM (24-hour)")
    if end_time is not None and not TIME_PATTERN.match(end_time):
        raise ActionError("end_time must be HH:MM (24-hour) or null")
    try:
        start = datetime.fromisoformat(f"{date}T{start_time}")
    except ValueError as error:
        raise ActionError(f"{date} is not a real day") from error
    end = datetime.fromisoformat(f"{date}T{end_time}") if end_time else start + timedelta(minutes=DEFAULT_MINUTES)
    if end <= start:
        raise ActionError("end_time must be after start_time")
    cursor = conn.execute(
        "INSERT INTO calendar_events (title, start_at, end_at, attendees, source_recording_id) VALUES (?, ?, ?, ?, ?)",
        (title.strip(), start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes"),
         ", ".join(name.strip() for name in attendees if name.strip()), source_recording_id))
    return get(conn, "events", cursor.lastrowid)


def propose_draft(conn: sqlite3.Connection, *, to: str, subject: str, body: str,
                  source_recording_id: str | None) -> dict:
    if not to.strip() or not subject.strip() or not body.strip():
        raise ActionError("to, subject and body are all needed")
    cursor = conn.execute(
        "INSERT INTO email_drafts (to_address, subject, body, source_recording_id) VALUES (?, ?, ?, ?)",
        (to.strip(), subject.strip(), body.strip(), source_recording_id))
    return get(conn, "drafts", cursor.lastrowid)


def get(conn: sqlite3.Connection, kind: str, row_id: int) -> dict:
    if not 0 < row_id <= MAX_ROW_ID:
        raise ActionError("not found")  # SQLite cannot even look up a number this large
    row = conn.execute(f"SELECT * FROM {_table(kind)} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise ActionError("not found")
    return {"kind": kind, **dict(row)}


def move(conn: sqlite3.Connection, kind: str, row_id: int, action: str) -> dict:
    """Confirm takes a proposal to confirmed. Cancel takes a proposal or a confirmed item to cancelled."""
    if action not in MOVES:
        raise ActionError("action must be confirm or cancel")
    current = get(conn, kind, row_id)
    required, target = MOVES[action]
    if current["status"] == "cancelled" or (required and current["status"] != required):
        raise ActionError(f"this item is already {current['status']}")
    conn.execute(f"UPDATE {_table(kind)} SET status = ? WHERE id = ?", (target, row_id))
    return {**current, "status": target}


def saved(conn: sqlite3.Connection) -> dict:
    events = [{"kind": "events", **dict(row)} for row in conn.execute(
        "SELECT * FROM calendar_events WHERE status != 'cancelled' ORDER BY start_at")]
    drafts = [{"kind": "drafts", **dict(row)} for row in conn.execute(
        "SELECT * FROM email_drafts WHERE status != 'cancelled' ORDER BY created_at DESC, id DESC")]
    return {"events": events, "drafts": drafts}


def _table(kind: str) -> str:
    if kind not in KINDS:
        raise ActionError("kind must be events or drafts")
    return KINDS[kind]
