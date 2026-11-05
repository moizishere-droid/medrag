import asyncio
import importlib
import json
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from medrag.api.models import ChatResponse
from medrag.api.streaming import chat_stream_response

main = importlib.import_module("medrag.api.main")


def test_stream_delta_precedes_completed_work():
    async def scenario():
        release, finished = Event(), Event()
        def work(emit):
            emit({"type": "delta", "text": "First "})
            assert release.wait(5)
            finished.set()
            return ChatResponse(answer="First answer", citations=[])
        async def connected():
            return False
        response = chat_stream_response(SimpleNamespace(is_disconnected=connected), work, lambda exc: "Failed")
        iterator = response.body_iterator
        try:
            first = await asyncio.wait_for(anext(iterator), 3)
            assert '"delta"' in first and not finished.is_set()
            release.set()
            last = await asyncio.wait_for(anext(iterator), 3)
            assert '"complete"' in last and finished.is_set()
        finally:
            release.set()
            await iterator.aclose()
    asyncio.run(scenario())


def test_disconnect_cancels_producer_at_next_event():
    async def scenario():
        release, finished = Event(), Event()
        def work(emit):
            try:
                emit({"type": "delta", "text": "First"})
                assert release.wait(5)
                emit({"type": "delta", "text": "Second"})
                pytest.fail("Cancelled work must not reach persistence")
            finally:
                finished.set()
        async def connected():
            return False
        iterator = chat_stream_response(SimpleNamespace(is_disconnected=connected), work, str).body_iterator
        await anext(iterator)
        await iterator.aclose()
        release.set()
        assert await asyncio.to_thread(finished.wait, 3)
    asyncio.run(scenario())


def test_stream_resolves_citations_and_commits_before_complete(client, pipeline, sid, monkeypatch):
    calls = []
    def generate(message, session_id, conn, **kwargs):
        calls.append(session_id)
        kwargs["on_event"]({"type": "delta", "text": pipeline.answer})
        return pipeline.answer, pipeline.results, pipeline.message_id
    monkeypatch.setattr(main, "generate_answer_with_memory", generate)
    response = client.post("/chat", headers={"Accept": "text/event-stream"}, json={"session_id": sid, "message": "Question?"})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert response.headers["content-type"].startswith("text/event-stream")
    assert events[0]["type"] == "delta" and events[-1]["type"] == "complete"
    assert events[-1]["citations"][0]["chunk_id"] == "c1"
    assert calls == [sid] and len(pipeline.citation_updates) == 1
    assert any(conn.committed for conn in main.app.state.pg_pool.returned)


def test_missing_session_is_rejected_before_stream_headers(client, pipeline, db, sid):
    db.exists = False
    response = client.post("/chat", headers={"Accept": "text/event-stream"}, json={"session_id": sid, "message": "Question?"})
    assert response.status_code == 404 and pipeline.calls == []


def test_stream_failure_is_sanitized_and_rolled_back(client, pipeline, sid, monkeypatch):
    def broken(message, session_id, conn, **kwargs):
        kwargs["on_event"]({"type": "delta", "text": "Partial"})
        raise RuntimeError("private database credentials")
    monkeypatch.setattr(main, "generate_answer_with_memory", broken)
    response = client.post("/chat", headers={"Accept": "text/event-stream"}, json={"session_id": sid, "message": "Question?"})
    assert '"error"' in response.text and '"complete"' not in response.text
    assert "private" not in response.text
    assert any(conn.rolled_back for conn in main.app.state.pg_pool.returned)


def test_hosted_api_prefix_retains_chat_rate_budget(state, pipeline, sid, monkeypatch):
    monkeypatch.setattr(main.settings, "auth_required", True)
    monkeypatch.setattr(main.auth, "token_owner", lambda *args: "test-user")
    monkeypatch.setattr(main.auth, "owns_session", lambda *args: True)
    buckets = []
    monkeypatch.setattr(main.auth, "rate_limit", lambda conn, key, limit: buckets.append((key, limit)))
    response = TestClient(main.app, root_path="/api").post("/api/chat", headers={"Authorization": "Bearer test"},
                                                            json={"session_id": sid, "message": "Question?"})
    assert response.status_code == 200
    assert ("chat:test-user", 10) in buckets
