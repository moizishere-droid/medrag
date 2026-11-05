from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from medrag.generation.language import complete_in_query_language, AnswerLanguageError


class TokenStream:
    def __init__(self, text, finish="stop"):
        self.text, self.finish, self.closed = text, finish, False

    def __iter__(self):
        for text in self.text:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text), finish_reason=None)])
        if self.finish:
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None), finish_reason=self.finish)])

    def close(self):
        self.closed = True


def model_client(*streams):
    create = Mock(side_effect=list(streams))
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def test_stream_emits_each_model_delta_and_closes_provider():
    stream = TokenStream(["An ", "answer [1]."])
    client, events = model_client(stream), []
    result = complete_in_query_language(client, "model", [{"role": "system", "content": "Evidence"}],
                                       "What is this?", on_event=events.append)
    assert result == "An answer [1]."
    assert events == [{"type": "delta", "text": "An "}, {"type": "delta", "text": "answer [1]."}]
    assert client.chat.completions.create.call_args.kwargs["stream"] is True
    assert stream.closed


@pytest.mark.parametrize("finish", [None, "length", "content_filter"])
def test_unfinished_or_filtered_stream_cannot_be_accepted(finish):
    stream = TokenStream(["Partial answer"], finish)
    with pytest.raises(AnswerLanguageError):
        complete_in_query_language(model_client(stream), "model", [], "What is this?", on_event=lambda event: None)
    assert stream.closed


def test_language_repair_resets_partial_output_before_second_attempt():
    first, second = TokenStream(["Это лекарство [1]."]), TokenStream(["This is a medicine [1]."])
    events = []
    answer = complete_in_query_language(model_client(first, second), "model", [{"role": "system", "content": "Evidence"}],
                                       "What is this medicine?", on_event=events.append)
    assert answer == "This is a medicine [1]."
    assert [event["type"] for event in events] == ["delta", "reset", "delta"]
    assert first.closed and second.closed


def test_client_cancellation_closes_the_provider_stream():
    stream = TokenStream(["First", "Second"])
    def cancelled(event):
        raise RuntimeError("client disconnected")
    with pytest.raises(RuntimeError, match="client disconnected"):
        complete_in_query_language(model_client(stream), "model", [], "What?", on_event=cancelled)
    assert stream.closed
