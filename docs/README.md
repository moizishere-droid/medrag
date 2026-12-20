# MedRAG documentation

Start here to find the current system documentation, verification evidence,
and the complete development history. The [project README](../README.md)
contains the architecture, live demo, installation instructions and release
summary. Dated reports retain historical measurements and decisions; they
do not necessarily describe the latest deployed configuration.

## Current engineering documentation

| Area | Document | Purpose |
| --- | --- | --- |
| Deployment | [Deployment preparation](deployment/deployment_preparation_report.md) | Packaging, dependencies, hosting preparation and historical readiness checks |
| Deployment | [Hosted application review](deployment/hosted_review.md) | Live demo, authentication, uploads, citations and streaming smoke checks |
| Deployment | [CI/CD for Modal](deployment/continuous_deployment.md) | Opt-in automated release, credential setup, health gates and rollback safeguards |
| Security | [Email confirmation](security/email_confirmation.md) | Registration, SMTP configuration, compatibility and hosted verification |
| Security | [Retrieval isolation](security/retrieval_isolation.md) | Privacy boundaries between accounts, chats and uploaded documents |
| Interface | [Interface redesign](interface/interface_redesign.md) | Frontend layout, authentication state and responsive behavior |
| Interface | [Source visuals](interface/source_visuals.md) | Tables, figures, citations and source rendering |
| Interface | [Streaming answers](interface/streaming.md) | Progressive delivery, API contract and persisted replies |
| Performance | [Latency optimization](performance/latency_optimization.md) | Latest optimization decisions, local parity checks and hosted timings |
| Performance | [Performance review](performance/performance_report.md) | Earlier direct-pipeline benchmarks and measurement boundaries |
| Performance | [Benchmark measurements](performance/performance_benchmark.json) | Recorded historical performance samples |
| Evaluation | [RAG quality evaluation](evaluation/quality_evaluation.md) | 120 questions, source coverage, metrics, results and limitations |
| Engineering | [Project review](reviews/project_review.md) | Cross-component findings, verification and known limits |
| Engineering | [Historical audit inventory](audit/inventory.json) | Per-file inventory from the earlier project audit; paths reflect that snapshot |

For deployment commands, consult the [local Docker guide](../deploy/README.local.md),
[development guide](../deploy/README.development.md),
[portable hosting guide](../deploy/README.md), and
[Modal guide](../deploy/README.modal.md). The actual evaluation dataset and
per-case [results](../data/eval/quality_results_v1.json) remain in `data/eval/`.

## Complete development history

All 23 original phase reports are preserved in `phases/`, including the
testing audit and CI implementation. Use the latest reports above for
current release evidence and the dated phase reports to trace how the
project was built.

| Phase | Report |
| --- | --- |
| 00 | [Problem statement and architecture](phases/phase00_report.md) |
| 01 | [Environment setup](phases/phase01_report.md) |
| 02 | [PubMed ingestion](phases/phase02_report.md) |
| 03 | [OpenFDA ingestion](phases/phase03_report.md) |
| 04 | [WHO guidelines ingestion](phases/phase04_report.md) |
| 05 | [Text chunking](phases/phase05_report.md) |
| 06 | [Text embeddings](phases/phase06_report.md) |
| 07 | [Image embeddings](phases/phase07_report.md) |
| 08 | [Qdrant vector database](phases/phase08_report.md) |
| 09 | [BM25 sparse retrieval](phases/phase09_report.md) |
| 10 | [Hybrid retrieval and reciprocal rank fusion](phases/phase10_report.md) |
| 11 | [Cross-encoder reranking](phases/phase11_report.md) |
| 12 | [Medical named-entity recognition](phases/phase12_report.md) |
| 13 | [Neo4j knowledge graph](phases/phase13_report.md) |
| 14 | [LLM answer generation](phases/phase14_report.md) |
| 15 | [Citation system](phases/phase15_report.md) |
| 16 | [PostgreSQL chat memory](phases/phase16_report.md) |
| 17 | [Historical RAGAS evaluation](phases/phase17_report.md) |
| 18 | [FastAPI backend](phases/phase18_report.md) |
| 19 | [Private document uploads](phases/phase19_report.md) |
| 20 | [Streamlit frontend](phases/phase20_report.md) |
| 21 | [Testing and engineering audit](phases/phase21_report.md) |
| 22 | [CI and release delivery](phases/phase22_report.md) |

## Maintenance convention

- Add new feature or verification reports under the relevant area above.
- Preserve dated experiment results instead of overwriting them with an
  incompatible benchmark; identify the model, dataset, settings and date.
- Keep generated local test output in the ignored `ci-reports/` folder;
  version selected evidence and reproducible result snapshots deliberately.
- Update this index and the project README when a report is added or moved.
