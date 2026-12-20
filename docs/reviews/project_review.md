# MedRAG project review

Reviewed 5 November 2026; hosted streaming verification updated 6 November 2026. This is the current engineering review, not the later
15-page explanation guide. No GitHub push was performed. The user performed the Modal deployments.

## Scope and architecture

The repository retains its existing RAG design: source ingestion from PubMed,
OpenFDA and WHO; source-aware chunking; stored dense text and CLIP image
embeddings; Qdrant dense/BM25 retrieval; reciprocal-rank fusion; cross-encoder
reranking; optional Neo4j label-extraction enrichment; OpenAI generation;
source citations; PostgreSQL accounts/chats; session-scoped private PDFs; and
a Streamlit interface behind a same-origin proxy. Modal and local Docker remain
the existing deployment targets. This is model integration and retrieval, not
training a new foundation model.

The inventory audit parses Python and notebook code, validates saved data
schemas, checks deterministic chunk IDs and duplicate consistency, validates
embedding dimensions/finiteness/index alignment, opens image/PDF assets, checks
verified-figure hashes and resolves graph/figure references. Its per-file record
is [the historical audit inventory](../audit/inventory.json). Generated environments, database storage, caches and
credentials are excluded. Structural validation is not a clinical review of
every source statement, a visual inspection of every PDF page, or proof that a
saved vector encodes the exact current text. No paid re-embedding or retraining
was justified by the artifact checks.

## Issues fixed in place

1. Evaluation and the evaluation runner used an older model default than the
   application. They now share DEFAULT_GENERATION_MODEL; the stale unit test
   checks that the runtime uses that shared default. The runtime model remains
   gpt-5.6-luna. Historical RAGAS results still identify their original model;
   they must not be presented as fresh scores for this release.
2. Qdrant read its API key only from exported environment variables, overlooking
   typed settings loaded from .env. It now accepts either source and the example
   includes the optional key.
3. Corpus ingestion could skip missing chunks and appear successful. It now
   rejects missing/duplicate chunk identities and conflicting index metadata
   before loading encoders or writing the affected source.
4. The blood-pressure translation guard could match the substring eye inside
   they. It now recognizes whole English eye-related words and Urdu eye terms.
5. The audit traversed local tooling and could hash completed deployment secrets
   and downloaded credential files. It now prunes generated directories before
   descent and excludes credential contents before reading/hashing.
6. The audit did not recognize the verified figure manifest, incorrectly
   reporting valid new figures as dangling. It now validates their hashes and
   includes their references. It also validates the compressed prepared graph.
7. GitHub workflow files described in the README were missing from this checkout.
   A current test/build workflow now checks browser authentication, unit/API/UI,
   isolated integration services, combined coverage and packaged service startup.
   Local workflow lint passes. Its first remote run still requires your push.
   Current deployment documentation no longer claims a registry release workflow
   exists in this checkout.
8. Retrieval paths now overlap; length-grouped ONNX scoring, explicit reasoning
   budgets, source-catalog warmup and stage timings improve performance without
   reducing the evidence candidate pool. See [the performance report](../performance/performance_report.md) for measured
   results and tradeoffs.

Files were updated in place. No alternate old/new application implementation or
backup source copy was created. Phase reports and notebooks remain provenance
for experiments, rather than competing deployed applications.

## Verification

- Artifact audit: zero reported integrity issues; 4,725 PubMed, 13,167 OpenFDA and
  4,804 WHO unique chunks. All 17 notebooks have no saved error outputs.
- Final Linux suites: 401 unit/API/interface tests and 57 integration tests
  passed, totaling 458 Python tests. Streaming, reranker batching and source
  catalog warmup are included in this run.
- Browser authentication scripts: 5 passed.
- Final combined statement coverage: 90.22%, above the 85% CI gate.
- Real ONNX-versus-PyTorch checks passed for mixed lengths, including batches
  large enough to activate length grouping. The additional padding/order test
  passed locally.
- The Modal deployment definition imports successfully without deploying.
- Backend and frontend serving images build. The local proxy checks passed for
  dependency health, required authentication, anonymous denial, proxied API
  documentation/schema, frontend and frontend health.
- The configured local Docker address is http://localhost:8503 in this checkout.
  Another process serves port 8501. Use the configured address for review.

Local raw test evidence is in ignored ci-reports. Current source and generated
inventory can be reviewed without exposing credentials.

## Limits and your review before pushing

The final measured warm pipeline samples are 3.801-5.384 seconds; a universal
four-second maximum has not been demonstrated. These are local direct-pipeline
samples, not hosted end-to-end timings. Low reasoning effort is an explicit
speed/quality tradeoff; manually review answer quality before release.

Automated graph extraction retains NER/negation noise, so graph relationships
remain candidate evidence subordinate to numbered source context. Topic tagging
indicates source retrieval scope, not a clinically verified classification of
every passage. Coverage varies by source and topic. OCR and image-question chat
remain unimplemented. Historical evaluation is a small, noisy judge-based
sample. Clinical accuracy, perfect grounding and universal language correctness
are not guaranteed by software test results.

Before approving the push, review the local interface: sign in, refresh, ask an
English question and an Urdu question/table, test a follow-up, inspect citations
and a verified source figure, upload a synthetic text PDF, and verify that another
chat/account cannot retrieve it. Confirm the wording and response time are
acceptable. Do not use patient information for this review.

The user deployed the reviewed application to Modal. Its hosted user-flow checks
are recorded in hosted_review.md; selected hosted requests took about 8-10
seconds. The later streaming feature was redeployed by the user and verified live on
6 November: 181 text deltas arrived before completion, final citations persisted,
and the browser showed progressive text and retained history after refresh. GitHub CI for this uncommitted
revision remains pending the user-approved push.
The code license remains an author decision; provider documents and model assets
retain their original terms. The reference PDF and exactly 15-page guide are
reserved for after your verification and push, as requested.


## Streaming follow-up

The chat now streams genuine model deltas through the existing /chat route and
renders them progressively in Streamlit. Progress is visible during source
search. Both JSON and streaming representations use one atomic chat pipeline.
Language repair clears a rejected draft; incomplete streams are not stored as
completed answers. Sources appear after successful final persistence.

Tests cover early delivery, provider closure, disconnect cancellation, partial
answer failure, real PostgreSQL persistence/rollback, UI response cleanup and
proxy-prefixed chat rate limits. A real model-only probe emitted 44 deltas; first
text arrived at 3.644 seconds and completion at 3.976 seconds. This single short
probe excludes retrieval, the application API and browser and is not a hosted
latency promise. See streaming.md for the protocol and limitations.
