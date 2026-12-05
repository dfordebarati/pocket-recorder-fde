"""Proposals from the chat: stored as proposed, saved only by Confirm, and the app has no way to send mail."""

import pathlib

import pytest

from app import actions, agent, db


def test_confirm_is_the_only_way_in(client):
    seen, proposals = set(), []
    reply = agent.run_tool("propose_calendar_event", {
        "title": "Follow-up with Ravi", "date": "2026-12-08", "start_time": "15:00", "end_time": None,
        "attendees": ["Ravi", " "], "segment_id": 999}, seen, proposals)
    assert "waiting for the user's Confirm" in reply
    [event] = proposals
    assert (event["status"], event["start_at"], event["end_at"], event["attendees"], event["source_recording_id"]) == \
        ("proposed", "2026-12-08T15:00", "2026-12-08T15:30", "Ravi", None)

    assert client.post(f"/api/events/{event['id']}/confirm").json()["status"] == "confirmed"
    assert client.post(f"/api/events/{event['id']}/confirm").status_code == 400
    assert [item["status"] for item in client.get("/api/saved").json()["events"]] == ["confirmed"]
    assert client.post(f"/api/events/{event['id']}/cancel").json()["status"] == "cancelled"
    assert client.get("/api/saved").json()["events"] == []
    assert client.post("/api/events/12345/confirm").status_code == 404
    assert client.post("/api/people/1/confirm").status_code == 400


def test_draft_waits_for_confirm(client):
    proposals = []
    agent.run_tool("draft_email", {"to": "Ravi", "subject": "Purchase order", "body": "Sending the PO today.",
                                   "segment_id": None}, set(), proposals)
    [draft] = proposals
    assert client.get("/api/saved").json()["drafts"][0]["status"] == "proposed"
    assert client.post(f"/api/drafts/{draft['id']}/confirm").json()["status"] == "confirmed"


@pytest.mark.parametrize("arguments", [
    {"date": "next Tuesday", "start_time": "15:00", "end_time": None},
    {"date": "2026-02-30", "start_time": "15:00", "end_time": None},
    {"date": "2026-12-08", "start_time": "3 pm", "end_time": None},
    {"date": "2026-12-08", "start_time": "15:00", "end_time": "14:00"},
])
def test_bad_event_details_are_refused(client, arguments):
    with db.connect() as conn, pytest.raises(actions.ActionError):
        actions.propose_event(conn, title="Call", attendees=[], source_recording_id=None, **arguments)


def test_answer_with_only_a_proposal_is_kept():
    proposal = {"kind": "drafts", "id": 1}
    result = agent.finalize({"found": False, "answer": "Your draft to Ravi is waiting for your Confirm [5].",
                             "segment_ids": []}, set(), [proposal])
    assert result["answer"] == "Your draft to Ravi is waiting for your Confirm." and result["proposals"] == [proposal]


def test_no_code_can_send_mail():
    source = "\n".join(path.read_text(encoding="utf-8") for path in pathlib.Path("app").glob("*.py"))
    for word in ("smtplib", "sendmail", "send_message", "gmail"):
        assert word not in source


def test_an_id_too_large_for_sqlite_is_404(client):
    assert client.post("/api/events/99999999999999999999/confirm").status_code == 404
