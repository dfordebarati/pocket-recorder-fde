"""Turns one transcript into a title, a summary, named speakers, action items (who asked whom), orders, meetings
and people.
The model returns segment ids and dates; this module checks every one before anything is stored."""

import math
import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app import db, llm

CALENDAR_DAYS = 14
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ActionItem(BaseModel):
    owner: str | None = Field(description="Name of the person who will do it, or null if the transcript does not make it clear")
    assigned_by: str | None = Field(description="Name of the person who asked for it, or null if the owner took it on themselves or it is unclear")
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


class OrderLine(BaseModel):
    item: str = Field(description="What is ordered, short, such as 'blue cotton' or 'maroon silk saree'")
    quantity: float | None = Field(description="How many or how much, as a number, or null if not said")
    unit: str | None = Field(description="Unit as said, such as metres, pieces, boxes or kg; null for a plain count")
    unit_price: float | None = Field(description="Price of one unit as a number, as said, or null")


class Order(BaseModel):
    customer: str | None = Field(description="Who is buying, by name if said, otherwise null")
    lines: list[OrderLine]
    advance: float | None = Field(description="Amount paid or promised up front, as a number, or null")
    delivery_phrase: str | None = Field(description="The words used for the delivery day, exactly as said, or null")
    delivery_date: str | None = Field(description="Delivery day as YYYY-MM-DD from the calendar, or null")
    segment_id: int = Field(description="Id of the segment where the order is placed")


class SpeakerName(BaseModel):
    speaker: int = Field(description="The number from a speaker label in the transcript, 1 for S1")
    name: str | None = Field(description="The speaker's name, only if the conversation shows it, otherwise null")
    role: str | None = Field(description="Their role if clear, such as shop owner, customer or staff, otherwise null")


class Analysis(BaseModel):
    title: str = Field(description="Two to five words naming the conversation, sentence case")
    summary: str = Field(description="Two or three plain sentences: what was discussed and decided")
    speakers: list[SpeakerName]
    action_items: list[ActionItem]
    orders: list[Order]
    meetings: list[Meeting]
    people: list[Person]


SYSTEM = """You read transcripts from a pocket voice recorder worn by a busy founder and pull out what they need to act on.

Rules:
- Use only what the transcript says. Never invent people, tasks, dates or times.
- Each line carries a speaker label (S1, S2, ...) found from the voices; S? means unknown. Use the labels to tell who said what.
- In speakers, give a label a name only when the conversation shows it: someone is addressed by name and that label answers, or a speaker introduces themselves. Add a role (shop owner, customer, staff, vendor) only if it is clear. Otherwise leave them null.
- For each action item, owner is who will do it and assigned_by is who asked for it. Use names from the speakers when known. assigned_by is null when the owner took it on themselves.
- Resolve relative dates ("by Thursday", "next Tuesday", "the 9th", "tomorrow evening") with the calendar given, counting from the recording day. Keep the original words in the phrase field. If a day cannot be pinned down, the date is null.
- Orders are goods or services someone actually orders or agrees to buy in the conversation, with quantities. Copy every number as said and never add up totals; the app does the arithmetic. A price mentioned without anything being ordered is not an order.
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
    transcript = "\n".join(f"[{segment['id']}] {_stamp(segment['start_ms'])} S{segment['speaker'] or '?'}: {segment['text']}" for segment in segments)
    return (f"Recorded: {recorded.strftime('%A %d %B %Y, %H:%M')}\n\n"
            f"Calendar:\n{calendar_table(recorded.date())}\n\n"
            f"Transcript, one segment per line as [segment_id] mm:ss speaker: text:\n{transcript}")


def analyse(recording_id: str) -> None:
    """Analyses one transcribed recording and replaces its stored insights. Raises llm.LLMError."""
    with db.connect() as conn:
        recording = conn.execute("SELECT recorded_at FROM recordings WHERE id = ?", (recording_id,)).fetchone()
        segments = [dict(row) for row in conn.execute(
            "SELECT id, start_ms, text, speaker FROM segments WHERE recording_id = ? ORDER BY start_ms", (recording_id,))]
    if not segments:
        _store(recording_id, Analysis(title="", summary="No speech in this clip.", speakers=[], action_items=[], orders=[], meetings=[], people=[]), {})
        return
    result = llm.structured(SYSTEM, build_prompt(recording["recorded_at"], segments), Analysis)
    _store(recording_id, result, {segment["id"]: segment["start_ms"] for segment in segments})


def _store(recording_id: str, result: Analysis, starts: dict[int, int]) -> None:
    # Only ids from this recording's transcript become timestamps; anything else is dropped to null.
    said_at = starts.get
    with db.connect() as conn:
        for table in ("action_items", "orders", "meetings", "people"):  # order lines go with their order
            conn.execute(f"DELETE FROM {table} WHERE recording_id = ?", (recording_id,))
        conn.executemany(
            "INSERT INTO action_items (recording_id, owner, assigned_by, task, due_phrase, due_date, said_at_ms) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(recording_id, _text(item.owner), _text(item.assigned_by), item.task.strip(), _text(item.due_phrase),
              _valid(item.due_date, DATE_PATTERN), said_at(item.segment_id)) for item in result.action_items if item.task.strip()])
        for order in result.orders:
            lines = [line for line in order.lines if line.item.strip()]
            if not lines:
                continue
            order_id = conn.execute(
                "INSERT INTO orders (recording_id, customer, advance, delivery_phrase, delivery_date, said_at_ms) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (recording_id, _text(order.customer), _amount(order.advance), _text(order.delivery_phrase),
                 _valid(order.delivery_date, DATE_PATTERN), said_at(order.segment_id))).lastrowid
            conn.executemany(
                "INSERT INTO order_lines (order_id, item, quantity, unit, unit_price) VALUES (?, ?, ?, ?, ?)",
                [(order_id, line.item.strip(), _amount(line.quantity), _text(line.unit), _amount(line.unit_price))
                 for line in lines])
        conn.executemany(
            "INSERT INTO meetings (recording_id, what, date_phrase, date, time, said_at_ms) VALUES (?, ?, ?, ?, ?, ?)",
            [(recording_id, meeting.what.strip(), _text(meeting.date_phrase), _valid(meeting.date, DATE_PATTERN),
              _valid(meeting.time, TIME_PATTERN), said_at(meeting.segment_id)) for meeting in result.meetings if meeting.what.strip()])
        conn.executemany(
            "INSERT INTO people (recording_id, name, role) VALUES (?, ?, ?)",
            [(recording_id, person.name.strip(), _text(person.role)) for person in result.people if person.name.strip()])
        # Only speakers the voice detection found get a name; a label the model made up matches no row.
        conn.execute("UPDATE speakers SET name = NULL, role = NULL WHERE recording_id = ?", (recording_id,))
        conn.executemany("UPDATE speakers SET name = ?, role = ? WHERE recording_id = ? AND speaker = ?",
                         [(_text(item.name), _text(item.role), recording_id, item.speaker) for item in result.speakers])
        # A title from a sample's file name wins over the model's. A recorder upload's title always comes
        # from the model, so a re-run replaces it instead of keeping a title written from an older transcript.
        title = _text(result.title)
        conn.execute("""UPDATE recordings SET summary = ?,
                          title = CASE WHEN source = 'sample' THEN COALESCE(title, ?) ELSE ? END
                        WHERE id = ?""",
                     (result.summary.strip(), title, title, recording_id))


def _text(value: str | None) -> str | None:
    return value.strip() if value and value.strip() else None


def _amount(value: float | None) -> float | None:
    """A quantity or price the model read: kept only when it is a real, non-negative number."""
    return value if value is not None and math.isfinite(value) and value >= 0 else None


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
