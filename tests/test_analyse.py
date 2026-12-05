"""Analysis storage with a stand-in model: what the model returns is checked before it is saved,
and the recording endpoint serves the result. No test calls the real model."""

from datetime import date

from app import analyse, config, db, llm, worker
from tests.test_upload import post

RECORDING_ID = "rec-01_2026-11-05T14-32-10"


def add_transcript(lines):
    with db.connect() as conn:
        conn.executemany("INSERT INTO segments (recording_id, start_ms, end_ms, text) VALUES (?, ?, ?, ?)",
                         [(RECORDING_ID, start, start + 4000, text) for start, text in lines])
        return [row["id"] for row in conn.execute("SELECT id FROM segments ORDER BY start_ms")]


def fake_model(monkeypatch, result):
    seen = {}

    def structured(system, prompt, schema, **_):
        seen["prompt"] = prompt
        return result

    monkeypatch.setattr(llm, "structured", structured)
    return seen


def test_calendar_names_the_right_weekdays():
    table = analyse.calendar_table(date(2026, 12, 1)).splitlines()
    assert table[0] == "Tuesday 2026-12-01 (recording day)"
    assert table[2] == "Thursday 2026-12-03"
    assert len(table) == analyse.CALENDAR_DAYS


def test_analysis_is_checked_then_served(client, monkeypatch):
    assert post(client).status_code == 201
    first, second = add_transcript([(0, "Hi Ravi."), (14400, "I will send the purchase order by Thursday.")])
    seen = fake_model(monkeypatch, analyse.Analysis(
        title="Vendor call",
        summary="Ananya will send the order.",
        action_items=[
            analyse.ActionItem(owner="Ananya", task="Send the purchase order", due_phrase="by Thursday",
                               due_date="2026-11-12", segment_id=second),
            analyse.ActionItem(owner=" ", task="Made up", due_phrase=None, due_date="Thursday", segment_id=999),
        ],
        meetings=[analyse.Meeting(what="Follow-up call", date_phrase="next Tuesday", date="2026-02-30",
                                  time="3 pm", segment_id=first)],
        people=[analyse.Person(name="Ravi", role=None), analyse.Person(name=" ", role=None)],
    ))

    analyse.analyse(RECORDING_ID)

    assert "Thursday 2026-11-05 (recording day)" in seen["prompt"]
    assert f"[{second}] 00:14 I will send the purchase order" in seen["prompt"]
    body = client.get(f"/api/recordings/{RECORDING_ID}").json()
    assert body["title"] == "Vendor call" and body["summary"] == "Ananya will send the order."
    real, invented = body["action_items"]
    assert (real["due_date"], real["said_at_ms"]) == ("2026-11-12", 14400)
    # An id from outside this transcript and a date that is not a date are dropped, not stored.
    assert (invented["owner"], invented["due_date"], invented["said_at_ms"]) == (None, None, None)
    [meeting] = body["meetings"]
    assert (meeting["date"], meeting["time"], meeting["said_at_ms"]) == (None, None, 0)
    assert body["people"] == [{"name": "Ravi", "role": None}]


def test_a_title_from_the_file_name_is_kept(client, monkeypatch):
    assert post(client).status_code == 201
    with db.connect() as conn:
        conn.execute("UPDATE recordings SET title = 'Hiring sync' WHERE id = ?", (RECORDING_ID,))
    add_transcript([(0, "Final interviews are on Monday.")])
    fake_model(monkeypatch, analyse.Analysis(title="Interview planning", summary="Interviews.",
                                             action_items=[], meetings=[], people=[]))
    analyse.analyse(RECORDING_ID)
    assert client.get(f"/api/recordings/{RECORDING_ID}").json()["title"] == "Hiring sync"


def test_silence_skips_the_model(client, monkeypatch):
    assert post(client).status_code == 201
    monkeypatch.setattr(llm, "structured", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("called")))
    analyse.analyse(RECORDING_ID)
    body = client.get(f"/api/recordings/{RECORDING_ID}").json()
    assert body["summary"] == "No speech in this clip." and body["title"] is None


def test_failure_text_hides_the_laptop_folder():
    error = OSError(f"Invalid data found when processing input: '{config.AUDIO_DIR / 'clip.wav'}'")
    assert str(config.AUDIO_DIR) not in worker._shown(error)
