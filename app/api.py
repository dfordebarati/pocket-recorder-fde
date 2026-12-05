"""JSON API for the dashboard: the recording list, one recording with its transcript and insights,
its audio file, full-text search, the chat, and the Confirm or Cancel buttons for what the chat proposes."""

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import actions, agent, config, db, llm, orders, search

router = APIRouter(prefix="/api")

LIST_COLUMNS = ("id, device_id, recorded_at, duration_ms, battery_pct, source, title, status, error, "
                "summary IS NOT NULL AS analysed")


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
        segments = conn.execute("SELECT id, start_ms, end_ms, text, speaker FROM segments "
                                "WHERE recording_id = ? ORDER BY start_ms", (recording_id,)).fetchall()
        action_items = conn.execute("SELECT id, owner, assigned_by, task, due_phrase, due_date, said_at_ms, done FROM action_items "
                                    "WHERE recording_id = ? ORDER BY said_at_ms IS NULL, said_at_ms, id", (recording_id,)).fetchall()
        meetings = conn.execute("SELECT id, what, date_phrase, date, time, said_at_ms FROM meetings "
                                "WHERE recording_id = ? ORDER BY date IS NULL, date, time IS NULL, time, said_at_ms", (recording_id,)).fetchall()
        people = conn.execute("SELECT name, role FROM people WHERE recording_id = ? ORDER BY id",
                              (recording_id,)).fetchall()
        recording_orders = orders.list_orders(conn, recording_id=recording_id)
        speakers = conn.execute("SELECT speaker, name, role, talk_ms FROM speakers WHERE recording_id = ? ORDER BY speaker",
                                (recording_id,)).fetchall()
    return {**dict(row), "segments": rows(segments), "action_items": rows(action_items),
            "meetings": rows(meetings), "people": rows(people), "speakers": rows(speakers),
            "orders": recording_orders}


def rows(result: list) -> list[dict]:
    return [dict(row) for row in result]


@router.get("/recordings/{recording_id}/audio")
def get_audio(recording_id: str) -> FileResponse:
    with db.connect() as conn:
        row = conn.execute("SELECT audio_file FROM recordings WHERE id = ?",
                           (recording_id,)).fetchone()
    path = config.AUDIO_DIR / row["audio_file"] if row else None
    if path is None or not path.is_file():
        raise HTTPException(404, "recording not found")
    return FileResponse(path)


@router.get("/search")
def search_transcripts(q: str = "") -> dict:
    with db.connect() as conn:
        hits = search.search(conn, q, limit=50)
    return {"query": q, "hits": hits}


class ChatTurn(BaseModel):
    role: str
    text: str


class ChatRequest(BaseModel):
    question: str
    history: list[ChatTurn] = []


@router.post("/chat")
def chat(request: ChatRequest) -> dict:
    question = request.question.strip()
    if not question:
        raise HTTPException(400, "question is empty")
    if not config.LLM_ENABLED:
        raise HTTPException(503, "Chat needs ANTHROPIC_API_KEY in .env")
    try:
        return agent.ask(question, [turn.model_dump() for turn in request.history])
    except llm.LLMError as error:
        raise HTTPException(502, str(error)) from error


@router.get("/orders")
def list_orders() -> dict:
    with db.connect() as conn:
        found = orders.list_orders(conn)
    return {"orders": found, "summary": orders.summary(found)}


@router.get("/saved")
def saved_items() -> dict:
    with db.connect() as conn:
        return actions.saved(conn)


@router.post("/{kind}/{item_id}/{action}")
def press(kind: str, item_id: int, action: str) -> dict:
    """The Confirm and Cancel buttons. Confirm is the only way a proposal becomes a saved event or draft."""
    try:
        with db.connect() as conn:
            return actions.move(conn, kind, item_id, action)
    except actions.ActionError as error:
        raise HTTPException(404 if str(error) == "not found" else 400, str(error)) from error
