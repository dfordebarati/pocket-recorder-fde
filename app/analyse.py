"""Turns one transcript into a title, a summary, action items, meetings and people.
The model returns segment ids and dates; this module checks every one before anything is stored."""

import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app import db, llm

CALENDAR_DAYS = 14
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ActionItem(BaseModel):
    owner: str | None = Field(description="Name of the person who will do it, or null if the transcript does not make it clear")
    task: str = Field(description="What will be done, short, starting with a verb")
    due_phrase: str | None = Field(description="The words used for the deadline, exactly as said, or null")
    due_date: str | None = Field(description="Deadline as YYYY-MM-DD from the calendar, or null if no day can be read")
    segment_id: int = Field(description="Id of the segment where it is said")


class Meeting(BaseModel):
    what: str = Field(description="The meeting or event, short")
    date_phrase: str | None = Field(description="The words used for the day, exactly as said, or null")
    date: str | None = Field(description="Day as YYYY-MM-DD from the calendar, or null")
    time: str | None = Field(description="Start time as 24-hour HH:MM, or null if no time was said")
    segment_id: int = Field(description="Id of the segment where it is said")


class Person(BaseModel):
    name: str
    role: str | None = Field(description="Role or company if the transcript says it, otherwise null")


class Analysis(BaseModel):
    title: str = Field(description="Two to five words naming the conversation, sentence case")
    summary: str = Field(description="Two or three plain sentences: what was discussed and decided")
    action_items: list[ActionItem]
    meetings: list[Meeting]
    people: list[Person]


SYSTEM = """You read transcripts from a pocket voice recorder worn by a busy founder and pull out what they need to act on.

Rules:
- Use only what the transcript says. Never invent people, tasks, dates or times.
- The transcript has no speaker labels. Name an owner only when the conversation makes it clear who speaks (for example, someone is greeted by name and the next line answers). Otherwise the owner is null.
- Resolve relative dates ("by Thursday", "next Tuesday", "the 9th", "tomorrow evening") with the calendar given, counting from the recording day. Keep the original words in the phrase field. If a day cannot be pinned down, the date is null.
- Meetings are calls, meetings, demos, interviews or other events at a given day or time, past or future.
- Action items are things someone committed to or was asked to do.
- People are everyone named in the conversation.
- Every segment_id must be one of the ids in the transcript."""


def calendar_table(recorded_day: date) -> str:
    """A fixed table of the next days, so the model looks dates up instead of counting weekdays."""
    lines = []
    for offset in range(CALENDAR_DAYS):
        day = recorded_day + timedelta(days=offset)
        note = " (recording day)" if offset == 0 else " (tomorrow)" if offset == 1 else ""
        lines.append(f"{day.strftime('%A')} {day.isoformat()}{note}")
    return "\n".join(lines)


def build_prompt(recorded_at: str, segments: list[dict]) -> str:
    recorded = datetime.fromisoformat(recorded_at)
    transcript = "\n".join(f"[{segment['id']}] {_stamp(segment['start_ms'])} {segment['text']}" for segment in segments)
    return (f"Recorded: {recorded.strftime('%A %d %B %Y, %H:%M')}\n\n"
            f"Calendar:\n{calendar_table(recorded.date())}\n\n"
            f"Transcript, one segment per line as [segment_id] mm:ss text:\n{transcript}")


def analyse(recording_id: str) -> None:
    """Analyses one transcribed recording and replaces its stored insights. Raises llm.LLMError."""
    with db.connect() as conn:
        recording = conn.execute("SELECT recorded_at FROM recordings WHERE id = ?", (recording_id,)).fetchone()
        segments = [dict(row) for row in conn.execute(
            "SELECT id, start_ms, text FROM segments WHERE recording_id = ? ORDER BY start_ms", (recording_id,))]
    if not segments:
        _store(recording_id, Analysis(title="", summary="No speech in this clip.", action_items=[], meetings=[], people=[]), {})
        return
    result = llm.structured(SYSTEM, build_prompt(recording["recorded_at"], segments), Analysis)
    _store(recording_id, result, {segment["id"]: segment["start_ms"] for segment in segments})


def _store(recording_id: str, result: Analysis, starts: dict[int, int]) -> None:
    # Only ids from this recording's transcript become timestamps; anything else is dropped to null.
    said_at = starts.get
    with db.connect() as conn:
        for table in ("action_items", "meetings", "people"):
            conn.execute(f"DELETE FROM {table} WHERE recording_id = ?", (recording_id,))
        conn.executemany(
            "INSERT INTO action_items (recording_id, owner, task, due_phrase, due_date, said_at_ms) VALUES (?, ?, ?, ?, ?, ?)",
            [(recording_id, _text(item.owner), item.task.strip(), _text(item.due_phrase),
              _valid(item.due_date, DATE_PATTERN), said_at(item.segment_id)) for item in result.action_items if item.task.strip()])
        conn.executemany(
            "INSERT INTO meetings (recording_id, what, date_phrase, date, time, said_at_ms) VALUES (?, ?, ?, ?, ?, ?)",
            [(recording_id, meeting.what.strip(), _text(meeting.date_phrase), _valid(meeting.date, DATE_PATTERN),
              _valid(meeting.time, TIME_PATTERN), said_at(meeting.segment_id)) for meeting in result.meetings if meeting.what.strip()])
        conn.executemany(
            "INSERT INTO people (recording_id, name, role) VALUES (?, ?, ?)",
            [(recording_id, person.name.strip(), _text(person.role)) for person in result.people if person.name.strip()])
        # A title from the sample file name wins over the model's; uploads from the recorder have none.
        conn.execute("UPDATE recordings SET summary = ?, title = COALESCE(title, ?) WHERE id = ?",
                     (result.summary.strip(), _text(result.title), recording_id))


def _text(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def _valid(value: str | None, pattern: re.Pattern) -> str | None:
    if not value or not pattern.match(value):
        return None
    if pattern is DATE_PATTERN:
        try:
            date.fromisoformat(value)
        except ValueError:
            return None
    return value


def _stamp(ms: int) -> str:
    seconds = ms // 1000
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
