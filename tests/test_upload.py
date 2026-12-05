"""POST /upload against the hand-off contract in the brief: status codes, the id format,
recorder retries, the empty battery field, and inputs that must be refused."""

import io
import sqlite3
import wave

import pytest

from app import config

CONTRACT_FIELDS = {
    "device_id": "rec-01",
    "recorded_at": "2026-11-05T14:32:10+05:30",
    "duration_ms": "8200",
    "battery_pct": "",
}


def wav_bytes(seconds: float = 0.2) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


def post(client, fields=None, with_audio=True):
    files = {"audio": ("clip.wav", wav_bytes(), "audio/wav")} if with_audio else None
    return client.post("/upload", data=fields or CONTRACT_FIELDS, files=files)


def stored_rows():
    with sqlite3.connect(config.DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM recordings").fetchall()


def test_saves_clip_and_answers_with_contract_id(client):
    response = post(client)

    assert response.status_code == 201
    assert response.json() == {"id": "rec-01_2026-11-05T14-32-10", "status": "saved"}
    [row] = stored_rows()
    assert row["recorded_at"] == "2026-11-05T14:32:10+05:30"
    assert row["recorded_at_utc"] == "2026-11-05T09:02:10Z"
    assert row["duration_ms"] == 8200
    assert row["status"] == "queued"
    assert (config.AUDIO_DIR / row["audio_file"]).stat().st_size > 0


def test_empty_battery_is_stored_as_null_and_a_number_as_a_number(client):
    post(client)
    post(client, {**CONTRACT_FIELDS, "device_id": "rec-02", "battery_pct": "76"})

    battery = {row["device_id"]: row["battery_pct"] for row in stored_rows()}
    assert battery == {"rec-01": None, "rec-02": 76}


def test_repeat_upload_returns_same_id_and_stores_nothing_new(client):
    first = post(client)
    second = post(client)

    assert second.status_code == 201
    assert second.json() == first.json()
    assert len(stored_rows()) == 1


def test_missing_audio_is_400(client):
    response = post(client, with_audio=False)

    assert response.status_code == 400
    assert stored_rows() == []


def test_start_time_without_zone_is_400(client):
    response = post(client, {**CONTRACT_FIELDS, "recorded_at": "2026-11-05T14:32:10"})

    assert response.status_code == 400
    assert "time zone" in response.json()["detail"]


def test_device_id_cannot_reach_outside_the_audio_folder(client):
    response = post(client, {**CONTRACT_FIELDS, "device_id": "../escape"})

    assert response.status_code == 400
    assert stored_rows() == []


@pytest.mark.parametrize("field, value", [
    ("duration_ms", "99999999999999999999"),
    ("duration_ms", "1e30"),
    ("recorded_at", "0001-01-01T00:00:00+14:00"),
])
def test_extreme_values_are_400_not_a_crash(client, field, value):
    response = post(client, {**CONTRACT_FIELDS, field: value})
    assert response.status_code == 400 and field in response.json()["detail"]
    assert not list(config.AUDIO_DIR.glob("*"))


def test_ids_differing_only_in_case_keep_separate_audio(client):
    assert post(client).status_code == 201
    assert post(client, {**CONTRACT_FIELDS, "device_id": "REC-01"}).status_code == 201
    assert len(list(config.AUDIO_DIR.glob("*"))) == 2


def test_oversized_audio_is_refused_and_not_kept(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_AUDIO_BYTES", 1000)
    assert post(client).status_code == 400
    assert not list(config.AUDIO_DIR.glob("*"))


def test_audio_missing_from_disk_is_404(client):
    clip_id = post(client).json()["id"]
    for path in config.AUDIO_DIR.glob("*"):
        path.unlink()
    assert client.get(f"/api/recordings/{clip_id}/audio").status_code == 404


def test_audio_without_a_file_name_is_kept_byte_for_byte(client):
    # Hand-written firmware can leave filename= out of the audio part; the clip must still be stored.
    audio = wav_bytes() + bytes(range(256))
    response = client.post("/upload", data=CONTRACT_FIELDS, files={"audio": (None, audio)})
    assert response.status_code == 201
    [row] = stored_rows()
    assert (config.AUDIO_DIR / row["audio_file"]).read_bytes() == audio
