"""The chat's honesty checks with a stand-in model: invented sources are dropped, an answer with no real
source becomes the not-found sentence, and the endpoint refuses to run without a key."""

from app import agent, config, llm
from tests.test_analyse import RECORDING_ID, add_transcript
from tests.test_upload import post


def test_only_sources_the_tools_returned_survive(client):
    assert post(client).status_code == 201
    first, second = add_transcript([(0, "The demo is on December 10."), (5000, "Dry run on the 9th.")])
    raw = {"found": True, "answer": f"The demo is on 10 December [{second}, 999] after a dry run [{first}] .",
           "segment_ids": [second, 999, first]}
    result = agent.finalize(raw, {first, second})
    assert result["answer"] == "The demo is on 10 December [1] after a dry run [2]."
    assert [source["segment_id"] for source in result["sources"]] == [second, first]
    assert result["sources"][0]["recording_id"] == RECORDING_ID


def test_an_answer_without_a_real_source_is_not_found(client):
    raw = {"found": True, "answer": "Your wifi password is hunter2 [77].", "segment_ids": [77]}
    assert agent.finalize(raw, set()) == {"found": False, "answer": agent.NOT_FOUND, "sources": [], "proposals": []}
    assert agent.finalize({"found": False, "answer": "Not there.", "segment_ids": []}, {1})["answer"] == agent.NOT_FOUND


def test_search_tool_marks_what_it_returned(client):
    assert post(client).status_code == 201
    [segment] = add_transcript([(14400, "I will send the purchase order by Thursday.")])
    seen = set()
    text = agent.run_tool("search_transcripts", {"query": "purchase order", "date_from": None, "date_to": None}, seen)
    assert seen == {segment} and f"[{segment}]" in text and "at 00:14" in text
    assert agent.run_tool("search_transcripts", {"query": "wifi", "date_from": None, "date_to": None}, set()) == \
        "No segment matches those words."


def test_chat_endpoint_end_to_end(client, monkeypatch):
    assert post(client).status_code == 201
    [segment] = add_transcript([(0, "The investor demo is on December 10 at 11am.")])
    monkeypatch.setattr(config, "LLM_ENABLED", True)

    def fake_model(system, messages, tools, execute, schema, **_):
        execute("search_transcripts", {"query": "investor demo", "date_from": None, "date_to": None})
        return {"found": True, "answer": f"10 December at 11am [{segment}] [{segment + 1}].", "segment_ids": [segment]}

    monkeypatch.setattr(llm, "run_tools", fake_model)
    body = client.post("/api/chat", json={"question": "When is the demo?", "history": []}).json()
    assert body["answer"] == "10 December at 11am [1]."
    assert body["sources"][0]["start_ms"] == 0


def test_chat_needs_a_key(client, monkeypatch):
    monkeypatch.setattr(config, "LLM_ENABLED", False)
    assert client.post("/api/chat", json={"question": "Anything?"}).status_code == 503
    assert client.post("/api/chat", json={"question": "  "}).status_code == 400


def test_old_citation_numbers_are_not_sent_back(monkeypatch):
    sent = {}

    def fake_model(system, messages, tools, execute, schema, **_):
        sent["messages"] = messages
        return {"found": False, "answer": "", "segment_ids": []}

    monkeypatch.setattr(llm, "run_tools", fake_model)
    agent.ask("And the dry run?", [{"role": "user", "text": "When is the demo?"},
                                   {"role": "assistant", "text": "On 10 December [1] at 11am [2]."}])
    assert [message["content"] for message in sent["messages"]] == \
        ["When is the demo?", "On 10 December  at 11am .", "And the dry run?"]
