"""SQLite storage: the schema for every table and one way to open a connection.
Every module goes through connect(), so rows read by column name and foreign keys are always enforced."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings (
    id              TEXT PRIMARY KEY,
    device_id       TEXT NOT NULL,
    recorded_at     TEXT NOT NULL,
    recorded_at_utc TEXT NOT NULL,
    duration_ms     INTEGER,
    battery_pct     INTEGER,
    audio_file      TEXT NOT NULL,
    source          TEXT NOT NULL CHECK (source IN ('upload', 'sample')),
    title           TEXT,
    summary         TEXT,
    status          TEXT NOT NULL DEFAULT 'queued'
                    CHECK (status IN ('queued', 'transcribing', 'analysing', 'ready', 'failed')),
    error           TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS recordings_by_time ON recordings (recorded_at_utc);
CREATE INDEX IF NOT EXISTS recordings_by_status ON recordings (status);

CREATE TABLE IF NOT EXISTS segments (
    id           INTEGER PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    start_ms     INTEGER NOT NULL,
    end_ms       INTEGER NOT NULL,
    text         TEXT NOT NULL,
    speaker      INTEGER
);

CREATE TABLE IF NOT EXISTS speakers (
    recording_id TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    speaker      INTEGER NOT NULL,
    talk_ms      INTEGER NOT NULL,
    name         TEXT,
    role         TEXT,
    PRIMARY KEY (recording_id, speaker)
);
CREATE INDEX IF NOT EXISTS segments_by_recording ON segments (recording_id, start_ms);

CREATE VIRTUAL TABLE IF NOT EXISTS segments_fts USING fts5 (
    text, content = 'segments', content_rowid = 'id', tokenize = 'porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS segments_fts_insert AFTER INSERT ON segments BEGIN
    INSERT INTO segments_fts (rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS segments_fts_delete AFTER DELETE ON segments BEGIN
    INSERT INTO segments_fts (segments_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;

CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY,
    recording_id    TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    customer        TEXT,
    advance         REAL,
    delivery_phrase TEXT,
    delivery_date   TEXT,
    said_at_ms      INTEGER
);

CREATE TABLE IF NOT EXISTS order_lines (
    id         INTEGER PRIMARY KEY,
    order_id   INTEGER NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    item       TEXT NOT NULL,
    quantity   REAL,
    unit       TEXT,
    unit_price REAL
);

CREATE TABLE IF NOT EXISTS action_items (
    id           INTEGER PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    owner        TEXT,
    assigned_by  TEXT,
    task         TEXT NOT NULL,
    due_phrase   TEXT,
    due_date     TEXT,
    said_at_ms   INTEGER,
    done         INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS meetings (
    id           INTEGER PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    what         TEXT NOT NULL,
    date_phrase  TEXT,
    date         TEXT,
    time         TEXT,
    said_at_ms   INTEGER
);

CREATE TABLE IF NOT EXISTS people (
    id           INTEGER PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings (id) ON DELETE CASCADE,
    name         TEXT NOT NULL,
    role         TEXT
);

CREATE TABLE IF NOT EXISTS calendar_events (
    id                  INTEGER PRIMARY KEY,
    title               TEXT NOT NULL,
    start_at            TEXT NOT NULL,
    end_at              TEXT NOT NULL,
    attendees           TEXT NOT NULL DEFAULT '',
    source_recording_id TEXT REFERENCES recordings (id) ON DELETE SET NULL,
    status              TEXT NOT NULL DEFAULT 'proposed'
                        CHECK (status IN ('proposed', 'confirmed', 'cancelled')),
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS email_drafts (
    id                  INTEGER PRIMARY KEY,
    to_address          TEXT NOT NULL,
    subject             TEXT NOT NULL,
    body                TEXT NOT NULL,
    source_recording_id TEXT REFERENCES recordings (id) ON DELETE SET NULL,
    status              TEXT NOT NULL DEFAULT 'proposed'
                        CHECK (status IN ('proposed', 'confirmed', 'cancelled')),
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(config.DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # commits on success, rolls back on an exception
            yield conn
    finally:
        conn.close()


def init() -> None:
    config.AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        # WAL lets the dashboard read while the worker writes.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        # CREATE TABLE IF NOT EXISTS leaves older databases as they were, so later columns are added here.
        for table, column in (("segments", "speaker INTEGER"), ("action_items", "assigned_by TEXT")):
            if column.split()[0] not in {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
