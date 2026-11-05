import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("chat_stream_client", Path(__file__).resolve().parents[2] / "frontend/chat_stream.py")
stream = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stream)


def response(*events):
    return SimpleNamespace(headers={"Content-Type": "text/event-stream; charset=utf-8"},
                           iter_lines=lambda **kwargs: iter([": keep-alive", ""] + ["data: " + json.dumps(e) for e in events]))


def test_stream_client_renders_deltas_but_accepts_only_completed_answer():
    events = []
    result = stream.read_chat_response(response({"type": "delta", "text": "اردو"}, {"type": "reset", "message": "Retry"},
                                               {"type": "complete", "answer": "Final", "citations": []}), events.append)
    assert [event["type"] for event in events] == ["delta", "reset"]
    assert result == {"answer": "Final", "citations": []}


def test_stream_client_rejects_partial_output_without_completion():
    with pytest.raises(stream.ChatStreamError, match="ended early"):
        stream.read_chat_response(response({"type": "delta", "text": "Partial"}), lambda event: None)


def test_stream_client_surfaces_error_instead_of_accepting_partial_answer():
    with pytest.raises(stream.ChatStreamError, match="Try again"):
        stream.read_chat_response(response({"type": "error", "message": "Try again"}), lambda event: None)
