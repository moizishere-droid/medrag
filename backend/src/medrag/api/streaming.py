"""Bounded SSE transport for synchronous chat work, with disconnect cancellation."""
import json
import logging
from queue import Queue, Empty, Full
from threading import Event, Thread
from time import monotonic

from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger("medrag.api")


class StreamCancelled(Exception):
    """Stop provider consumption and roll back an unfinished chat."""


def chat_stream_response(request, work, public_error):
    queue = Queue(maxsize=64)
    cancelled = Event()
    started, first_token = monotonic(), False

    def emit(event):
        nonlocal first_token
        while not cancelled.is_set():
            try:
                queue.put(event, timeout=0.1)
                if event["type"] == "delta" and event.get("text", "").strip() and not first_token:
                    first_token = True
                    logger.info("Chat stream first text ready in %.3f seconds", monotonic() - started)
                return
            except Full:
                continue
        raise StreamCancelled()

    def produce():
        try:
            result = work(emit)
            emit({"type": "complete", **result.model_dump()})
        except StreamCancelled:
            pass
        except Exception as exc:
            try:
                emit({"type": "error", "message": public_error(exc)})
            except StreamCancelled:
                pass

    async def events():
        deadline = monotonic() + 90
        worker = Thread(target=produce, name="medrag-stream", daemon=True)
        worker.start()
        try:
            while True:
                if await request.is_disconnected():
                    break
                if monotonic() >= deadline:
                    event = {"type": "error", "message": "The answer timed out. Check chat history before retrying."}
                else:
                    try:
                        event = await run_in_threadpool(queue.get, True, 0.5)
                    except Empty:
                        yield ": keep-alive\n\n"
                        continue
                yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
                if event["type"] in {"complete", "error"}:
                    break
        finally:
            cancelled.set()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
