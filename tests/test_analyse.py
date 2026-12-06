"""Analysis storage with a stand-in model: what the model returns is checked before it is saved,
and the recording endpoint serves the result. No test calls the real model."""

from datetime import date

from app import analyse, config, db, diarize, llm, orders, worker
from tests.test_upload import post

RECORDING_ID = "rec-01_2026-11-05T14-32-10"


def add_transcript(lines, speakers=None):
    with db.connect() as conn:
        conn.executemany("INSERT INTO segments (recording_id, start_ms, end_ms, text, speaker) VALUES (?, ?, ?, ?, ?)",
                         [(RECORDING_ID, start, start + 4000, text, (speakers or {}).get(start))
                          for start, text in lines])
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
        speakers=[],
        action_items=[
            analyse.ActionItem(owner="Ananya", assigned_by="Ravi", task="Send the purchase order", due_phrase="by Thursday",
                               due_date="2026-11-12", segment_id=second),
            analyse.ActionItem(owner=" ", assigned_by=None, task="Made up", due_phrase=None, due_date="Thursday",
                               segment_id=999),
        ],
        orders=[],
        meetings=[analyse.Meeting(what="Follow-up call", date_phrase="next Tuesday", date="2026-02-30",
                                  time="3 pm", segment_id=first)],
        people=[analyse.Person(name="Ravi", role=None), analyse.Person(name=" ", role=None)],
    ))

    analyse.analyse(RECORDING_ID)

    assert "Thursday 2026-11-05 (recording day)" in seen["prompt"]
    assert f"[{second}] 00:14 S?: I will send the purchase order" in seen["prompt"]
    body = client.get(f"/api/recordings/{RECORDING_ID}").json()
    assert body["title"] == "Vendor call" and body["summary"] == "Ananya will send the order."
    real, invented = body["action_items"]
    assert (real["due_date"], real["said_at_ms"], real["assigned_by"]) == ("2026-11-12", 14400, "Ravi")
    # An id from outside this transcript and a date that is not a date are dropped, not stored.
    assert (invented["owner"], invented["due_date"], invented["said_at_ms"]) == (None, None, None)
    [meeting] = body["meetings"]
    assert (meeting["date"], meeting["time"], meeting["said_at_ms"]) == (None, None, 0)
    assert body["people"] == [{"name": "Ravi", "role": None}]


def test_a_title_from_the_file_name_is_kept(client, monkeypatch):
    assert post(client).status_code == 201
    with db.connect() as conn:
        conn.execute("UPDATE recordings SET title = 'Hiring sync', source = 'sample' WHERE id = ?", (RECORDING_ID,))
    add_transcript([(0, "Final interviews are on Monday.")])
    fake_model(monkeypatch, analyse.Analysis(title="Interview planning", summary="Interviews.", speakers=[],
                                             action_items=[], orders=[], meetings=[], people=[]))
    analyse.analyse(RECORDING_ID)
    assert client.get(f"/api/recordings/{RECORDING_ID}").json()["title"] == "Hiring sync"


def test_a_rerun_replaces_an_uploads_old_title(client, monkeypatch):
    assert post(client).status_code == 201
    add_transcript([(0, "Please send me the wiring photo.")])
    for title in ("Firing photo", "Wiring photo"):
        fake_model(monkeypatch, analyse.Analysis(title=title, summary="A photo.", speakers=[],
                                                 action_items=[], orders=[], meetings=[], people=[]))
        analyse.analyse(RECORDING_ID)
    assert client.get(f"/api/recordings/{RECORDING_ID}").json()["title"] == "Wiring photo"


def test_silence_skips_the_model(client, monkeypatch):
    assert post(client).status_code == 201
    monkeypatch.setattr(llm, "structured", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("called")))
    analyse.analyse(RECORDING_ID)
    body = client.get(f"/api/recordings/{RECORDING_ID}").json()
    assert body["summary"] == "No speech in this clip." and body["title"] is None


def test_failure_text_hides_the_laptop_folder():
    error = OSError(f"Invalid data found when processing input: '{config.AUDIO_DIR / 'clip.wav'}'")
    assert str(config.AUDIO_DIR) not in worker._shown(error)


def test_each_line_takes_the_speaker_who_talks_most_during_it():
    turns = [diarize.Turn(0, 3000, 1), diarize.Turn(3000, 9000, 2), diarize.Turn(9500, 12000, 1)]
    assert diarize.speaker_for(0, 2500, turns) == 1
    assert diarize.speaker_for(2000, 8000, turns) == 2  # 1 s of speaker 1, 5 s of speaker 2
    assert diarize.speaker_for(20000, 21000, turns) is None
    assert diarize.talk_time(turns) == {1: 5500, 2: 6000}


def test_speakers_are_named_only_when_the_voices_found_them(client, monkeypatch):
    assert post(client).status_code == 201
    first, second = add_transcript([(0, "Rekha, pack the sarees by Friday."), (4000, "Okay Mohan ji.")],
                                   speakers={0: 1, 4000: 2})
    with db.connect() as conn:
        conn.executemany("INSERT INTO speakers (recording_id, speaker, talk_ms) VALUES (?, ?, ?)",
                         [(RECORDING_ID, 1, 3000), (RECORDING_ID, 2, 1000)])
    seen = fake_model(monkeypatch, analyse.Analysis(
        title="Order packing", summary="Mohan asks Rekha to pack the order.",
        speakers=[analyse.SpeakerName(speaker=1, name="Mohan", role="shop owner"),
                  analyse.SpeakerName(speaker=2, name="Rekha", role="staff"),
                  analyse.SpeakerName(speaker=7, name="Invented", role=None)],
        action_items=[analyse.ActionItem(owner="Rekha", assigned_by="Mohan", task="Pack the sarees",
                                         due_phrase="by Friday", due_date=None, segment_id=first)],
        orders=[], meetings=[], people=[]))

    analyse.analyse(RECORDING_ID)

    assert f"[{first}] 00:00 S1: Rekha, pack the sarees" in seen["prompt"]
    assert f"[{second}] 00:04 S2: Okay Mohan ji." in seen["prompt"]
    body = client.get(f"/api/recordings/{RECORDING_ID}").json()
    assert body["speakers"] == [{"speaker": 1, "name": "Mohan", "role": "shop owner", "talk_ms": 3000},
                                {"speaker": 2, "name": "Rekha", "role": "staff", "talk_ms": 1000}]
    assert [segment["speaker"] for segment in body["segments"]] == [1, 2]
    [item] = body["action_items"]
    assert (item["owner"], item["assigned_by"]) == ("Rekha", "Mohan")


def test_orders_keep_the_numbers_said_and_the_app_does_the_sums(client, monkeypatch):
    assert post(client).status_code == 201
    [first] = add_transcript([(0, "Twenty metres of the blue cotton and three maroon sarees, delivered by Saturday.")])
    fake_model(monkeypatch, analyse.Analysis(
        title="Saree order", summary="An order.", speakers=[], action_items=[], meetings=[], people=[],
        orders=[
            analyse.Order(customer="Sunita Kapoor", advance=5000, delivery_phrase="by Saturday",
                          delivery_date="2026-11-07", segment_id=first, lines=[
                              analyse.OrderLine(item="blue cotton", quantity=20, unit="metres", unit_price=240),
                              analyse.OrderLine(item="maroon silk saree", quantity=3, unit=None, unit_price=4500)]),
            analyse.Order(customer=None, advance=-1, delivery_phrase=None, delivery_date="Saturday", segment_id=999,
                          lines=[analyse.OrderLine(item="lace", quantity=2, unit="metres", unit_price=None)]),
            analyse.Order(customer="Nobody", advance=None, delivery_phrase=None, delivery_date=None, segment_id=first,
                          lines=[analyse.OrderLine(item=" ", quantity=1, unit=None, unit_price=1)]),
        ]))

    analyse.analyse(RECORDING_ID)

    sunita, unpriced = client.get(f"/api/recordings/{RECORDING_ID}").json()["orders"]
    assert [line["total"] for line in sunita["lines"]] == [4800, 13500]
    assert (sunita["total"], sunita["advance"], sunita["due"], sunita["said_at_ms"]) == (18300, 5000, 13300, 0)
    # A missing price leaves the total unknown instead of a partial sum; bad numbers and ids are dropped.
    assert (unpriced["total"], unpriced["due"], unpriced["advance"], unpriced["delivery_date"], unpriced["said_at_ms"])         == (None, None, None, None, None)
    board = client.get("/api/orders").json()
    assert board["summary"] == {"orders": 2, "value": 18300, "advance": 5000, "due": 13300, "unpriced": 1}
    assert orders.describe(sunita) == ("Sunita Kapoor: 20 metres blue cotton at 240 each = 4800; "
                                       "3 maroon silk saree at 4500 each = 13500; total 18300, advance 5000, "
                                       "still due 13300; delivery by Saturday (2026-11-07)")


def test_a_unit_the_item_already_names_is_not_repeated():
    lines = [{"item": "packaging boxes", "quantity": 2000, "unit": "boxes", "unit_price": 42},
             {"item": "blue cotton", "quantity": 20, "unit": "metres", "unit_price": 240},
             {"item": "blouse pieces", "quantity": None, "unit": None, "unit_price": None}]
    labels = [line["label"] for line in orders.priced({"advance": None}, lines)["lines"]]
    assert labels == ["2000 packaging boxes", "20 metres blue cotton", "blouse pieces"]
