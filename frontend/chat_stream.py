"""Decode the chat event stream; a partial answer is never a completed message."""
import json


class ChatStreamError(RuntimeError):
    pass


def read_chat_response(response, on_event):
    content_type = getattr(response, "headers", {}).get("Content-Type", "")
    if not content_type.startswith("text/event-stream"):
        # Existing API clients can continue to request the JSON representation.
        return response.json()
    response.encoding = "utf-8"
    for line in response.iter_lines(chunk_size=1, decode_unicode=True):
        if not line or line.startswith(":"):
            continue
        if not line.startswith("data: "):
            continue
        try:
            event = json.loads(line[6:])
        except (ValueError, TypeError) as exc:
            raise ChatStreamError("The answer connection was interrupted. Check chat history before retrying.") from exc
        if not isinstance(event, dict):
            raise ChatStreamError("The answer service returned an invalid response.")
        kind = event.get("type")
        if kind == "complete":
            if not isinstance(event.get("answer"), str) or not isinstance(event.get("citations"), list):
                raise ChatStreamError("The answer service returned an incomplete response.")
            return {"answer": event["answer"], "citations": event["citations"]}
        if kind == "error":
            raise ChatStreamError(event.get("message") or "The answer could not be completed.")
        if kind in {"delta", "status", "reset"}:
            on_event(event)
    raise ChatStreamError("The answer connection ended early. Check chat history before retrying.")
