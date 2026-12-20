# Latency optimization: first actual answer text

Target: 1–2 seconds to first visible answer text on warm typical queries, with
5–7 seconds total as a secondary target. These are not measured results.

## Baseline

The previous live demo review on 20 December 2026 observed totals of 15.17,
12.32, 11.71, 9.42 and 10.28 seconds (mean 11.78). The November direct-pipeline
benchmark in `performance_benchmark.json` is historical; do not overwrite or
compare it as if it included browser and HTTP overhead. The previous live
first-text measurement was only a representative sample, not a latency
percentile. Brief progress status text is not a generated first token.

## Implemented and tested; matched performance comparison pending

- Read the exact recent history once (role/content only). The rewrite still
  receives four turns and generation keeps its existing configured window.
- Keep the same standalone/English query-rewrite decision. Do not broaden
  the heuristic without measuring retrieval parity on contextual queries.
- After rewriting, overlap the complete retrieval/reranking path with graph
  enrichment; no PostgreSQL cursor is shared across threads. Both must finish
  before generation.
- Skip redundant sidebar session/document reads on an already-selected
  conversation's submission rerun, using only the previous successful
  browser-session-local snapshot. Normal navigation and post-send reruns
  still refresh from the backend. Bounded, session-local WHO figure bytes can
  be reused during that submission rerun only; auth/ownership checks stay
  on the backend and logout clears frontend snapshots.
- Optional exact dense-embedding cache, disabled by default. A short TTL and
  LRU bound limit retention, keys are scoped to the exact conversation and
  model, and no raw question is retained in the key. Qdrant always searches
  current content with both original privacy filters; nothing caches answers,
  source passages or ranked results.
- True non-whitespace first-delta logging on the API; the Streamlit callback
  logs submit-to-first-render-enqueue and total duration. Browser paint and
  prior cold startup still need separate external measurement.
- Host-side Modal configuration permits comparing 1, 2, and 4 CPU/thread
  allocations. Default 1 CPU / 2 reranker threads stays unchanged; no
  additional resources should be deployed without cost approval.

No change to model, reasoning effort, precision, dense/sparse encoders,
RRF k, candidate pool, top five, source scope, graph facts, or citations.
The optimizations are designed for parity; answer accuracy has not yet been
independently established.

## Benchmark and test gates

1. Run isolated CI tests, including authentication, chat memory, graph
   enrichment, retrieval isolation, streaming and frontend regression suites.
2. Offline ONNX test: compare identical fixed 20-candidate pools per prompt
   at 1/2/4 threads; require exact ordered top-five IDs and scores within
   numerical tolerance. This isolates reranking, not overall retrieval.
   `python backend/scripts/benchmark_reranker_latency.py --threads 1 2 4 --repeats 3`
   (requires the already-cached model and full backend dependencies).
3. Only with approval for paid API requests, run the streaming direct pipeline
   benchmark: `python backend/scripts/benchmark_chat_latency.py --live`.
   It uses the guarded test database and records first actual text, first text
   after any rejected draft, total, stages, and ordered evidence IDs in a new
   candidate JSON file without replacing the historical baseline.
4. Compare the same live prompts in baseline and candidate deployments,
   including a follow-up, an Urdu request, a missing-evidence test, and a
   table/figure request. Capture actual first rendered text, full time, and
   source IDs. Repeat enough runs to report median and p95 rather than a
   single maximum. Compare answers for grounding, relevancy, claim support,
   citations, refusals and language consistency.
5. Review cloud database region/serving-region alignment and network stage
   durations only after the live metrics identify the bottleneck. No database
   migration or service location changes are part of this checkout.

Before redeployment on 20 December 2026, the user confirmed
the isolated Docker test image built successfully after pinning SciPy for
scispaCy compatibility. Selected PostgreSQL/authentication/graph integration
tests passed (44 tests, 29.72 seconds, one deprecation warning). Selected
authentication, email verification, latency, frontend, Modal configuration
and streaming unit tests passed (46 tests and 17 subtests, 11.98 seconds).

### Offline reranker results (20 December 2026)

Docker on the developer's Windows machine, fixed 20-candidate pools,
three prompts, three timed runs per prompt and thread count (27 runs).
Startup/export and warmup are excluded. All nine prompt/configuration
groups matched the baseline's ordered top five and FP32 score tolerance.

| ONNX threads | Diabetes median (s) | Hypertension median (s) | Metformin median (s) | Mean of medians (s) |
| --- | ---: | ---: | ---: | ---: |
| 1 | 3.46 | 3.22 | 4.25 | 3.65 |
| 2 (baseline) | 2.40 | 2.21 | 2.41 | 2.34 |
| 4 | 2.08 | 1.85 | 2.10 | 2.01 |

Four threads reduced the mean of medians by 14.0% relative to two,
but this does not establish the best Modal CPU allocation, live retrieval
quality, or overall first-text latency. The serving default remains unchanged.
The complete offline Python regression suite subsequently passed (420 tests,
17 subtests, 62 deselected, five warnings, 54.54 seconds). The first full
isolated integration run passed 60 of 62 tests; two startup/model tests
failed, with a Hugging Face model-cache permission error reported. The
disposable CI model cache needs to be writable by container UID 10001.
The cache was populated from the local cached model via a separate read-only
source mount, and its ownership was corrected. Both previously failed
startup/model tests then passed (2 tests, 69.23 seconds, 10 warnings).
The full integration suite then passed in one run (62 tests, 420 deselected,
10 warnings, 80.82 seconds). Combined with the unit run, 482 Python tests
and 17 subtests passed, with no failures. ONNX export/tracing warnings are
non-fatal for these tested inputs but should be monitored on dependency
upgrades. The user subsequently confirmed completing the packaged backend
and frontend build/smoke commands; the exact smoke output was not provided.

### Hosted smoke test — 20 December 2026

Following the successful Modal deployment, three sample questions were
submitted from a verified test account through the live browser frontend.
The time origin was immediately before the send action; the figures below
are the first observations of generated text and of a completed answer
in browser snapshots, not exact server TTFT or paint timestamps.

| Question | Conversation | First generated text observed (s) | Completion observed (s) |
| --- | --- | ---: | ---: |
| What is type 2 diabetes? | New | 11.23 | 14.83 |
| What is hypertension? | Existing | 5.10 | 9.43 |
| What is metformin used for? | Existing | 5.58 | 8.39 |

All three responses showed citations; the metformin response exposed WHO
and FDA references. Warm responses began within roughly 5–6 seconds and
completed within roughly 8–10 seconds in this small sample. The 1–2 second
first-text target was not demonstrated. Browser polling, conversation
creation, retrieval and generation all contribute to these observations;
they are not a matched before/after benchmark or a reliable latency
percentile. Real SMTP delivery and verified-login behavior also passed the
hosted smoke test. The [120-question hosted direct-pipeline quality evaluation](../evaluation/quality_evaluation.md)
subsequently completed; a matched latency comparison and server-side stage
timing review remain pending. The default Modal allocation was not increased.
