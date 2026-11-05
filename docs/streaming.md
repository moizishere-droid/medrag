# Streaming answers

The Streamlit chat now requests a real model stream. It shows a short source
search status, then renders text incrementally as OpenAI sends it. It does not
wait for a complete answer and then simulate typing.

The first visible answer text still waits for authentication, context rewriting,
retrieval and prompt preparation. Streaming improves the reading experience; it
does not establish a four-second total response limit.

## Contract

POST /chat keeps one shared chat pipeline. Clients request text/event-stream in
the Accept header for SSE; clients requesting JSON retain the same JSON response
contract. Both paths use the same authorization, session ownership, private PDF
filter, retrieval, model, language checks and citation persistence.

Events are JSON objects on SSE data lines:

- status: a brief progress message.
- delta: newly generated text.
- reset: discard a draft when a language/topic correction is needed.
- complete: the validated final answer and resolved citations, after SQL commit.
- error: discard the draft and show an actionable error; check history before
  retrying an interrupted connection because a completion may already be saved.

Keep-alive comments prevent an otherwise quiet connection during retrieval. A
bounded queue limits buffered draft data. Disconnects cancel work at the next
callback, close provider streams and roll back unfinished transactions. Slow
network/database work already in flight may take until its existing timeout or
next callback to stop; disconnect is not an instantaneous remote kill switch.

Draft text is visible before final language/topic checks. It may be replaced if
the existing repair pass is required. Empty, truncated, filtered or interrupted
provider streams are not accepted as completed answers. Final citations and
source assets appear after completion. Partial drafts are never intentionally
stored as assistant history.

The API rate-budget path now also removes the configured /api root prefix before
classifying /chat, preserving its chat-specific limit behind the deployment
proxy. JSON and SSE requests share that same bucket; no extra chat route or
parallel application version was introduced.

## Deployment and verification

This change updates backend generation/transport and the Streamlit interface.
Redeploy deploy/modal_app.py to publish both together. A prior successful Modal
deployment does not contain later local edits. No corpus reset or new database
provisioning is needed for this feature.

Regression checks cover early token delivery before completion, cancellation,
stream truncation, language repair/reset, error redaction, missing sessions,
proxy-prefixed rate limits, frontend draft removal and real PostgreSQL atomic
persistence. See project_review.md for the final verification record.

Implementation follows the official [OpenAI streaming documentation](https://developers.openai.com/api/docs/guides/streaming-responses).

The final local checks passed 401 unit/API/interface and 57 integration tests,
with 90.22% combined statement coverage. Both serving images build. A short
real-model request emitted 44 text chunks before completion. Its first chunk
arrived at 3.644 seconds and total time was 3.976 seconds; this excludes retrieval,
the app API and browser and must not be presented as a hosted response limit.

## Hosted verification - 6 November 2026

The user redeployed this feature. Live API verification received 181 nonempty
text deltas before the completion event. First text took 7.992 seconds and final
completion took 9.523 seconds for that sample. The final answer and its two
citations matched saved history. Browser verification also observed the writing
status and streaming cursor before final sources appeared; refresh restored the
completed conversation. Public health/authentication/proxy checks all passed.
See hosted_review.md for scope and limitations.
