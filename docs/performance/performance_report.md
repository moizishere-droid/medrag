# Current performance review

The later latency-optimization candidate targeting first visible answer text
is documented in [latency optimization](latency_optimization.md). Its full
runtime benchmark has not yet been completed.

Measured 5 November 2026. These are warm, direct Python pipeline samples, not
browser response times or a hosted service guarantee.

| Question | Seconds | Retrieval | Answer generation |
|---|---:|---:|---:|
| What is type 2 diabetes? | 5.384 | 3.413 | 1.959 |
| What is hypertension? | 4.819 | 2.491 | 2.322 |
| What is metformin used for? | 3.801 | 2.091 | 1.696 |

The three-to-four-second target is **not met for every sample**. The maximum
was 5.384 seconds before HTTP, authentication, proxy and browser overhead.
Three questions cannot establish a latency percentile or maximum under load.
Cold starts, database pauses, follow-up rewriting, longer answers and language
repair can take longer.

## Implemented changes

- Dense and sparse embedding/search paths overlap. Both retain the same privacy
  filter; fusion still resolves dense results first so ties remain stable.
- FP32 ONNX reranking groups candidates into batches of four by effective length,
  removing only trailing padding and restoring original candidate order. It keeps
  all candidates, the same tokenizer, the same 512-token model limit and the same
  model weights. No quantization or candidate reduction was adopted.
- Source table/figure catalogs load during retrieval warmup instead of the first
  question. This transfers work to startup rather than removing readiness checks.
- Luna answer reasoning is explicitly low, configurable with
  GENERATION_REASONING_EFFORT. Query rewriting uses none. The official
  [model documentation](https://developers.openai.com/api/docs/models/gpt-5.6-luna)
  lists medium as the provider default. This budget change needs answer-quality
  review; a speed improvement does not prove unchanged clinical accuracy.
- Logs separate dense embedding, dense search, sparse embedding, sparse search,
  reranking and the overall chat stages without logging question text.

In the final samples, reranking took 1.645, 1.943 and 1.575 seconds. Before
length grouping, corresponding samples took 3.810, 3.599 and 2.044 seconds.
The same ordered top-five chunk IDs were returned for all three questions.
Network and generated answer variability prevent treating the overall before/
after measurements as a controlled experiment.

## Measurement boundaries

The run read the existing curated corpus through local Docker Qdrant and wrote
short-lived chats only to the disposable medrag_chat_test database. Neo4j used
the synthetic integration fixture, so these timings do not establish the cost
of a populated cloud graph. The test chats were removed afterward. Startup,
HTTP/authentication, browser rendering and final API citation persistence were
excluded. The benchmark saves timings, answer lengths and evidence IDs, not
answer contents or API credentials.

The current samples are in performance_benchmark.json. The benchmark script
requires --live before paid API calls. Hosted checks of English, Urdu, follow-ups, missing evidence and uploads are
recorded in [the hosted review](../deployment/hosted_review.md). The 6 November streaming sample delivered first
text at 7.992 seconds and completed at 9.523 seconds. This is progressive delivery,
not a four-second latency result; broader load and cold-start timing remain
separate checks.
