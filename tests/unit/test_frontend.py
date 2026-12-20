"""Streamlit state transitions with an offline HTTP backend."""
from pathlib import Path
from types import SimpleNamespace
import json
import pytest

from streamlit.testing.v1 import AppTest


@pytest.mark.parametrize("failed", [False, True])
def test_streaming_turn_commits_only_complete_output_and_closes_response(monkeypatch, failed):
    calls, closed = [], []
    def response(data):
        return SimpleNamespace(status_code=200, json=lambda: data, raise_for_status=lambda: None)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False}))
    def request(method, url, **kwargs):
        if url.endswith("/sessions"):
            return response({"sessions": [{"session_id": "a", "title": "Test"}]})
        if url.endswith("/chat"):
            calls.append(kwargs)
            events = [{"type": "delta", "text": "PARTIAL_DRAFT"}]
            events.append({"type": "error", "message": "Stream failed. Try again."} if failed else
                          {"type": "complete", "answer": "Final answer", "citations": []})
            return SimpleNamespace(status_code=200, headers={"Content-Type": "text/event-stream"},
                                   raise_for_status=lambda: None, close=lambda: closed.append(True),
                                   iter_lines=lambda **kw: iter(["data: " + json.dumps(e) for e in events]))
        return response({"messages": []})
    monkeypatch.setattr("requests.request", request)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "frontend/streamlit_app.py")).run(timeout=15)
    app.chat_input[0].set_value("What is diabetes?").run(timeout=15)
    assert not app.exception
    assert app.session_state.messages[-1]["content"] == ("Stream failed. Try again." if failed else "Final answer")
    assert all("PARTIAL_DRAFT" not in message["content"] for message in app.session_state.messages)
    assert calls[0]["stream"] is True and calls[0]["headers"]["Accept"] == "text/event-stream"
    assert closed == [True]


def test_source_table_and_figure_render_after_history_reload(monkeypatch):
    import io
    import requests
    from PIL import Image
    image = io.BytesIO()
    Image.new("RGB", (2, 2), "white").save(image, format="PNG")
    calls = []
    citation = {"marker": 1, "chunk_id": "table", "source": "who", "source_id": "diabetes",
                "title": "WHO evidence", "url": None,
                "table": {"rows": [["Treatment", "Evidence"], ["A", "B"]], "page_number": 2},
                "images": [{"filename": "figure.png", "page_number": 4, "figure_number": "1"}]}
    def response(data):
        return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None, status_code=200)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False}))
    def request(method, url, **kwargs):
        if "/media/who/" in url:
            calls.append(url)
            return SimpleNamespace(content=image.getvalue(), raise_for_status=lambda: None, status_code=200)
        if url.endswith("/health"):
            return response({"status": "ok", "dependencies": {"postgres": "ok"}})
        if url.endswith("/sessions"):
            return response({"sessions": [{"session_id": "a", "title": "Evidence"}]})
        return response({"messages": [{"role": "assistant", "content": "Answer [1]", "citations": [citation]}]})
    monkeypatch.setattr("requests.request", request)
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path)).run()
    assert not app.exception
    assert len(app.table) == 1
    assert app.table[0].value.iloc[1, 0] == "A"
    assert len(app.image) == 1
    assert "PDF page 5" in app.image[0].captions[0]
    assert len(calls) == 1
    assert any("PDF page 3" in c.value for c in app.caption)
    # An unavailable media file must not erase the answer or source table.
    original = request
    def unavailable(method, url, **kwargs):
        if "/media/who/" in url:
            raise requests.ConnectionError("offline")
        return original(method, url, **kwargs)
    monkeypatch.setattr("requests.request", unavailable)
    app.run()
    assert not app.exception and len(app.table) == 1
    assert any("temporarily unavailable" in warning.value for warning in app.warning)


def test_unavailable_backend_can_be_retried(monkeypatch):
    import requests
    monkeypatch.setattr("requests.get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("not ready")))
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path)).run()
    assert not app.exception
    assert app.button[0].label == "Retry connection"
    monkeypatch.setattr("requests.get", lambda *a, **k: SimpleNamespace(json=lambda: {"required": True}, raise_for_status=lambda: None, status_code=200))
    monkeypatch.setattr("requests.request", lambda *a, **k: SimpleNamespace(json=lambda: {"sessions": []}, raise_for_status=lambda: None, status_code=200))
    app.button[0].click().run(timeout=15)
    assert not app.exception
    assert any(button.label == "Overview" for button in app.button)
    assert not any("temporarily unavailable" in warning.value for warning in app.warning)


def test_question_is_drawn_before_request_and_sources_are_grouped(monkeypatch):
    import streamlit as st
    events = []
    original_write = st.write
    def write(value, *args, **kwargs):
        if value == "What is diabetes?":
            events.append("draw")
        return original_write(value, *args, **kwargs)
    monkeypatch.setattr(st, "write", write)
    def response(data):
        return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None, status_code=200)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False, "dependencies": {"postgres": "ok"}}))
    def request(method, url, **kwargs):
        if url.endswith("/chat"):
            assert events == ["draw"]
            events.append("request")
            citations = [dict(marker=n, source="user_upload", source_id="doc", title="diabetes.pdf", url=None) for n in (1, 2)]
            return response({"answer": "Answer [1][2]", "citations": citations})
        return response({"sessions": []})
    monkeypatch.setattr("requests.request", request)
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path))
    app.session_state.current_session_id = "a"
    app.session_state.messages = []
    app.run()
    app.chat_input[0].set_value("What is diabetes?").run()
    assert not app.exception
    assert events[:2] == ["draw", "request"]
    assert app.expander[0].label == "Sources (1)"
    assert sum("diabetes.pdf" in m.value for m in app.markdown) == 1


def test_pending_turn_reuses_only_same_chat_sidebar_snapshot(monkeypatch):
    calls = []
    def response(data):
        return SimpleNamespace(status_code=200, json=lambda: data, raise_for_status=lambda: None)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False}))
    def request(method, url, **kwargs):
        calls.append((method, url))
        if url.endswith("/sessions"):
            return response({"sessions": [{"session_id": "a", "title": "Existing"}]})
        if url.endswith("/documents"):
            return response({"documents": []})
        if url.endswith("/chat"):
            # No redundant sidebar reads ahead of the real generation request.
            assert calls == [("POST", url)]
            return response({"answer": "Answer [1].", "citations": []})
        return response({"messages": []})
    monkeypatch.setattr("requests.request", request)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "frontend/streamlit_app.py"))
    app.session_state.current_session_id = "a"
    app.session_state.messages = []
    app.run()
    assert not app.exception
    calls.clear()
    app.chat_input[0].set_value("A question").run()
    assert not app.exception
    assert calls[0][0] == "POST" and calls[0][1].endswith("/chat")
    assert any(url.endswith("/sessions") for _, url in calls[1:])


def test_session_switch_loads_correct_history_and_scopes_upload_picker(monkeypatch):
    sessions = [{"session_id": sid, "title": "Same title", "created_at": "2026-10-06"} for sid in ("a", "b")]
    def response(data):
        return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None, status_code=200)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False}))
    def request(method, url, **kwargs):
        if url.endswith("/health"):
            return response({"status": "ok", "dependencies": {"postgres": "ok", "qdrant": "ok", "neo4j": "ok"}})
        if url.endswith("/sessions"):
            return response({"sessions": sessions})
        sid = url.rsplit("/", 1)[-1]
        return response({"messages": [{"role": "user", "content": f"History {sid}"}]})
    monkeypatch.setattr("requests.request", request)
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path)).run()
    assert not app.exception
    assert app.session_state.current_session_id == "a"
    assert len(set(app.sidebar.selectbox[0].options)) == 2
    assert app.chat_input[0].proto.accept_file
    assert list(app.chat_input[0].proto.file_type) == [".pdf"]
    assert app.query_params["chat"] == ["a"]
    assert not app.sidebar.expander
    assert not app.sidebar.success
    app.sidebar.selectbox[0].select("b").run()
    assert not app.exception
    assert app.session_state.current_session_id == "b"
    assert app.session_state.messages == [{"role": "user", "content": "History b"}]
    assert app.query_params["chat"] == ["b"]


def test_submission_survives_sidebar_rerun_and_updates_topic(monkeypatch):
    import streamlit as st
    calls = []
    sessions = [{"session_id": "a", "title": None}, {"session_id": "b", "title": None}]
    def response(data):
        return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None, status_code=200)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False, "dependencies": {"postgres": "ok"}}))
    interrupted = False
    def request(method, url, **kwargs):
        nonlocal interrupted
        if url.endswith("/sessions"):
            if st.session_state.get("pending_question") and not interrupted:
                interrupted = True
                st.rerun()  # formerly swallowed the chat widget's submission
            return response({"sessions": sessions})
        if url.endswith("/chat"):
            calls.append(kwargs["json"])
            sessions[0]["title"] = "Diabetes Type 2"
            return response({"answer": "Answer", "citations": []})
        return response({"messages": []})
    monkeypatch.setattr("requests.request", request)
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path)).run(timeout=15)
    app.chat_input[0].set_value("What is type 2 diabetes?").run(timeout=15)
    assert not app.exception
    assert calls == [{"session_id": "a", "message": "What is type 2 diabetes?"}]
    assert [m["content"] for m in app.session_state.messages] == ["What is type 2 diabetes?", "Answer"]
    assert app.sidebar.selectbox[0].value == "a"
    assert "Diabetes Type 2" in app.sidebar.selectbox[0].options


def test_interrupted_session_read_recovers_then_preserves_cached_chats(monkeypatch):
    import requests
    sessions = [{"session_id": "a", "title": "Diabetes"}]
    attempts = []
    failing = False
    def response(data):
        return SimpleNamespace(json=lambda: data, raise_for_status=lambda: None, status_code=200)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False, "dependencies": {"postgres": "ok"}}))
    def request(method, url, **kwargs):
        if url.endswith("/sessions"):
            attempts.append(url)
            if failing or len(attempts) == 1:
                raise requests.ConnectionError("RemoteDisconnected")
            return response({"sessions": sessions})
        return response({"messages": []})
    monkeypatch.setattr("requests.request", request)
    path = Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py"
    app = AppTest.from_file(str(path)).run(timeout=15)
    assert not app.exception
    assert len(attempts) >= 2
    failing = True
    app.run(timeout=15)
    assert not app.exception
    assert app.sidebar.selectbox[0].value == "a"
    assert any(b.label == "Retry loading chats" for b in app.sidebar.button)
    assert not any("No sessions yet" in message.value for message in app.sidebar.info)


def test_backend_status_is_not_exposed_in_workspace(monkeypatch):
    import requests
    def get(url,**kwargs):
        if url.endswith("/health"):
            return SimpleNamespace(status_code=503,json=lambda:{"status":"degraded","dependencies":{"qdrant":"unavailable"}},
                                   raise_for_status=lambda:(_ for _ in ()).throw(requests.HTTPError("503")))
        return SimpleNamespace(status_code=200,json=lambda:{"required":False},raise_for_status=lambda:None)
    monkeypatch.setattr("requests.get",get)
    monkeypatch.setattr("requests.request",lambda *a,**k:SimpleNamespace(status_code=200,json=lambda:{"sessions":[]},raise_for_status=lambda:None))
    path=Path(__file__).resolve().parents[2]/"frontend"/"streamlit_app.py"
    app=AppTest.from_file(str(path)).run(timeout=15)
    assert not app.exception
    assert not any("Backend:" in w.value for w in app.sidebar.warning)
    assert not app.sidebar.success
    assert app.chat_input


def test_sign_in_screen_does_not_treat_missing_context_cookie_as_login(monkeypatch):
    monkeypatch.setattr("requests.get",lambda *a,**k:SimpleNamespace(status_code=200,json=lambda:{"required":True},raise_for_status=lambda:None))
    path=Path(__file__).resolve().parents[2]/"frontend"/"streamlit_app.py"
    app=AppTest.from_file(str(path)).run(timeout=15)
    assert not app.exception
    assert not app.chat_input
    assert any(button.label == "Log in" for button in app.button)
    app.query_params["page"] = "login"
    app.run()
    assert any(title.value == "Welcome back" for title in app.title)


def test_original_source_excerpt_preserves_all_single_column_rows(monkeypatch):
    rows = [["Heading"], ["First recommendation"], ["Evidence rating"], ["Final recommendation"]]
    def response(data):
        return SimpleNamespace(status_code=200, json=lambda: data, raise_for_status=lambda: None)
    monkeypatch.setattr("requests.get", lambda *a, **k: response({"required": False, "dependencies": {"postgres": "ok"}}))
    def request(method, url, **kwargs):
        if url.endswith("/sessions"):
            return response({"sessions": [{"session_id": "a", "title": "Test"}]})
        return response({"messages": [{"role": "assistant", "content": "Answer", "citations": [
            {"marker": 1, "title": "WHO", "source": "who", "chunk_id": "test", "url": None,
             "table": {"rows": rows, "page_number": 27}, "images": []}]}]})
    monkeypatch.setattr("requests.request", request)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "frontend" / "streamlit_app.py")).run(timeout=15)
    assert not app.exception
    assert any("Original source excerpt" in e.label for e in app.expander)
    assert all(row[0] in [t.value for t in app.text] for row in rows)
    assert any("not translated" in c.value for c in app.caption)
