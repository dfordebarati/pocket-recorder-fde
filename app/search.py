"""Full-text search over transcript segments with SQLite FTS5. The dashboard's search box and the
agent's search_transcripts tool both use it, so both see the same results."""

import re
import sqlite3

WORD = re.compile(r"\w+")
# Control characters mark the matched words in snippets; they never occur in speech transcripts.
HIT_START, HIT_END = "\x02", "\x03"


def to_fts_query(text: str, match_any: bool = False) -> str | None:
    words = WORD.findall(text.lower())
    if not words:
        return None
    # Quoting each word stops user input from being read as FTS5 syntax.
    quoted = [f'"{word}"' for word in words]
    if match_any:
        return " OR ".join(quoted)
    quoted[-1] += "*"  # prefix match on the last word, so results appear while typing
    return " ".join(quoted)


def search(conn: sqlite3.Connection, text: str, *, limit: int = 20, match_any: bool = False,
           date_from: str | None = None, date_to: str | None = None) -> list[dict]:
    """Best-matching segments first. Dates are YYYY-MM-DD in the recording's own time zone."""
    query = to_fts_query(text, match_any)
    if query is None:
        return []
    rows = conn.execute(
        """SELECT s.id AS segment_id, s.recording_id, s.start_ms, s.end_ms, s.text, s.speaker, sp.name AS speaker_name,
                  snippet(segments_fts, 0, ?, ?, '…', 14) AS snippet,
                  r.title, r.recorded_at, r.device_id
           FROM segments_fts
           JOIN segments s ON s.id = segments_fts.rowid
           JOIN recordings r ON r.id = s.recording_id
           LEFT JOIN speakers sp ON sp.recording_id = s.recording_id AND sp.speaker = s.speaker
           WHERE segments_fts MATCH ?
             AND (? IS NULL OR substr(r.recorded_at, 1, 10) >= ?)
             AND (? IS NULL OR substr(r.recorded_at, 1, 10) <= ?)
           ORDER BY rank
           LIMIT ?""",
        (HIT_START, HIT_END, query, date_from, date_from, date_to, date_to, limit),
    ).fetchall()
    return [dict(row) for row in rows]
