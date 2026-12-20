# MedRAG

**Multilingual, evidence-grounded medical knowledge assistant using retrieval-augmented generation (RAG).**

MedRAG connects PubMed research, openFDA drug labels and WHO guidelines in a searchable conversation. It combines hybrid retrieval, cross-encoder reranking, knowledge-graph enrichment and streamed LLM answers with source citations. The project demonstrates an end-to-end AI/ML system, from data engineering and evaluation to a tested, containerized application deployed on Modal.

**[Live demo](https://moizishere-droid--medrag.modal.run/) | [GitHub](https://github.com/moizishere-droid/medrag) | [CI checks](https://github.com/moizishere-droid/medrag/actions) | [Documentation](docs/README.md) | [MIT License](LICENSE)**

> Educational research demo. Answers may be incomplete or incorrect. MedRAG is not a clinically validated service or a substitute for medical care. The hosted demo can take longer to start after inactivity, and free-tier database pauses can interrupt availability.

## Features

- **Medical knowledge retrieval:** 36 curated topics across PubMed, openFDA and WHO. Combines dense embeddings and BM25 sparse retrieval using reciprocal rank fusion, followed by cross-encoder reranking (20 candidates to five evidence chunks).
- **Grounded generation:** GPT-5.6 Luna produces progressive, cited answers and can acknowledge missing evidence. Neo4j adds drug-disease relationships when relevant.
- **Multilingual conversations:** answers follow the current question's language, with saved chat history and contextual follow-up support.
- **Source visualization:** original references, excerpts, available WHO tables and figures, and generated comparison tables.
- **Private research workspace:** user-specific conversations and PDF uploads restricted to the chat where they were indexed.
- **Verified authentication:** unique usernames and case-insensitive unique emails, email confirmation, username/email login and legacy account compatibility.
- **Engineering and delivery:** Docker packaging, isolated integration tests, coverage gates, GitHub Actions CI/CD with opt-in Modal deployment, and a live hosted demo.

Chat accepts text questions and PDFs. Image extraction and CLIP embeddings are implemented in the data pipeline, but image-question answering is not implemented.

## Architecture

```mermaid
flowchart LR
    Sources[PubMed / openFDA / WHO] --> Prep[Ingest, chunk and embed]
    Prep --> Q[(Qdrant: dense + sparse)]
    Prep --> G[(Neo4j: knowledge graph)]
    User[Streamlit workspace] --> API[FastAPI]
    API --> Search[Hybrid search + RRF]
    Q --> Search
    Search --> Rank[Cross-encoder: top 5]
    Rank --> Answer[GPT-5.6 Luna + citations]
    G --> Answer
    Answer --> User
    API <--> DB[(PostgreSQL: users + chats)]
    API --> PDF[Chat-scoped PDF indexing]
    PDF --> Q
```

| Layer | Technology |
| --- | --- |
| Ingestion and processing | Python, PubMed/openFDA/WHO source processing, spaCy and scispaCy |
| Retrieval | Qdrant, `text-embedding-3-small`, BM25, RRF (k=60) |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2`, FP32 ONNX Runtime |
| Generation | GPT-5.6 Luna, streamed cited responses, Neo4j graph enrichment |
| Application | FastAPI, Streamlit, PostgreSQL, SMTP email verification |
| Infrastructure | Docker, GitHub Actions, Modal, Qdrant Cloud, Neo4j Aura, Neon PostgreSQL |

## Evaluation and verification

### RAG quality (20 December 2026)

The hosted direct-pipeline benchmark evaluated **120 source-linked questions**: 40 each from PubMed, openFDA and WHO, spanning 36 topics. It used the deployed retrieval settings and production generation model, with curated evidence only.

| Source | Gold recall@5 | Reference agreement | Faithfulness | Relevance | Citation support |
| --- | ---: | ---: | ---: | ---: | ---: |
| PubMed | 97.50% | 97.50% | 100% | 97.50% | 98.75% |
| openFDA | 95.00% | 98.75% | 100% | 98.75% | 98.75% |
| WHO | 67.50% | 85.00% | 98.75% | 87.50% | 82.50% |
| **Overall** | **86.67%** | **93.75%** | **99.58%** | **94.58%** | **93.33%** |

Retrieval achieved **0.751 MRR@5** and **100% citation-index validity and presence**. The judge awarded full reference-agreement credit to 112 answers, partial credit to one, and zero to seven. Six of the seven came from WHO. Nine of the 16 exact-gold retrieval misses had alternative cited evidence supporting the reference answer in a local source spot review.

**Interpretation:** gold recall tracks annotated chunks, not exhaustive evidence coverage. Citation-index validity does not establish claim support. Answer-quality figures are same-model LLM-judge means (0/0.5/1 rubric), not independently verified clinical accuracy or RAGAS scores. Historical RAGAS results use a different generation model.

[Evaluation methodology and failure analysis](docs/evaluation/quality_evaluation.md) | [Benchmark dataset](data/eval/quality_benchmark_v1.json) | [All 120 per-case results](data/eval/quality_results_v1.json)

### Hosted response time (20 December 2026)

| Browser sample | First generated text observed | Complete response observed |
| --- | ---: | ---: |
| Type 2 diabetes (new conversation) | 11.23 s | 14.83 s |
| Hypertension (existing conversation) | 5.10 s | 9.43 s |
| Metformin (existing conversation) | 5.58 s | 8.39 s |

The warm samples began in approximately five to six seconds. The one-to-two-second first-text target remains unmet. These are three browser observations, not exact server TTFT, controlled before/after results or latency percentiles. See the [latency report](docs/performance/latency_optimization.md) and [earlier performance measurements](docs/performance/performance_report.md).

### Software testing and deployment

| Release check | Verified result |
| --- | --- |
| Unit/API/interface and evaluation tests | 429 passed in Docker; six additional budget-control tests passed separately |
| Isolated database and startup integration tests | 62 passed |
| Browser authentication-script tests | 10 passed |
| Earlier combined Python coverage run | 90.51% (85% CI gate) |
| Hosted authentication smoke test | Real verification email, pre-confirmation login denial, verified username/email login, chat restoration and sign-out |
| Hosted dependencies | Qdrant, Neo4j and PostgreSQL reported healthy |

The latest manual live deployment was verified on 20 December 2026. The combined coverage figure precedes the six additional budgeted-evaluation tests; the final GitHub CI run must verify the revision after push. GitHub Actions runs offline dataset validation, tests, container builds and packaged startup checks. An opt-in CD job deploys the tested `main` commit to the existing Modal app after CI succeeds and runs read-only hosted health checks. It remains disabled until the deployment secrets and `ENABLE_MODAL_DEPLOY` variable are configured; the first automated run is pending. See the [CI/CD setup and safeguards](docs/deployment/continuous_deployment.md).

## Run locally with Docker

Prerequisites: Docker Desktop with Linux containers (or Docker Engine with Compose), an OpenAI API key and internet access for the first build/model downloads. API requests may incur charges.

```powershell
git clone https://github.com/moizishere-droid/medrag.git
cd medrag
Copy-Item deploy/local.env.example deploy/local.env
notepad deploy/local.env
```

Set `OPENAI_API_KEY`, `PUBMED_EMAIL`, and different strong passwords for PostgreSQL and Neo4j. Configure the SMTP sender settings in `deploy/local.env` if you want to register a new account; see [email confirmation setup](docs/security/email_confirmation.md). Without SMTP, new registrations fail closed. Keep completed credentials private and do not overwrite an existing configuration.

```powershell
docker compose --env-file deploy/local.env -f deploy/compose.local.yml up -d --build
```

Open **[http://localhost:8501](http://localhost:8501)**. API documentation: **[http://localhost:8501/api/docs](http://localhost:8501/api/docs)**. Docker initializes the curated corpus using saved chunks, embeddings and graph artifacts. First startup can take several minutes; later starts reuse persistent data and model caches. If port 8501 is occupied, set `MEDRAG_LOCAL_PORT=8503` and open `http://localhost:8503` instead.

```powershell
# Check status and startup progress
docker compose --env-file deploy/local.env -f deploy/compose.local.yml ps -a
docker compose --env-file deploy/local.env -f deploy/compose.local.yml logs --tail=100 bootstrap api ui proxy

# Stop without deleting persistent data
docker compose --env-file deploy/local.env -f deploy/compose.local.yml down
```

Do not add `-v` unless you intend to delete the stack's persistent volumes. The root `docker-compose.yml` starts development databases only.

[Docker quickstart](deploy/README.local.md) | [Manual development](deploy/README.development.md) | [Portable HTTPS hosting](deploy/README.md) | [Modal deployment guide](deploy/README.modal.md)

## Repository structure

```text
medrag/
├── backend/      API, retrieval, generation, ingestion and storage
├── frontend/     Streamlit interface and authentication bridge
├── data/         Curated corpus, saved embeddings, graph and evaluation
├── notebooks/    Experiments and development research
├── tests/        Unit, API, frontend and integration tests
├── deploy/       Docker, Modal and deployment verification
├── docs/         Organized technical documentation and phase reports
└── .github/      GitHub Actions CI/CD
```

## Documentation

All **23 development phase reports (00-22)** are preserved. The [complete documentation index](docs/README.md) links every report and explains the maintenance convention.

| Area | Key documents |
| --- | --- |
| Development history | [All 23 phase reports](docs/phases/) |
| Deployment | [Preparation](docs/deployment/deployment_preparation_report.md), [hosted review](docs/deployment/hosted_review.md), [CI/CD](docs/deployment/continuous_deployment.md) |
| Authentication and security | [Email confirmation](docs/security/email_confirmation.md), [retrieval isolation](docs/security/retrieval_isolation.md) |
| Interface | [Frontend redesign](docs/interface/interface_redesign.md), [source visuals](docs/interface/source_visuals.md), [streaming](docs/interface/streaming.md) |
| Performance | [Latency optimization](docs/performance/latency_optimization.md), [performance review](docs/performance/performance_report.md), [benchmark data](docs/performance/performance_benchmark.json) |
| Evaluation | [120-question quality report](docs/evaluation/quality_evaluation.md), [results JSON](data/eval/quality_results_v1.json) |
| Engineering review | [Project findings](docs/reviews/project_review.md), [historical audit inventory](docs/audit/inventory.json) |

Dated phase reports and audit artifacts preserve historical decisions, experiments and evidence; the current evaluation and verification sections summarize the latest measured results.

## Known limitations and future work

- WHO retrieval is weaker than PubMed and openFDA; improve guideline retrieval and annotation of alternative supporting chunks.
- The one-to-two-second first-text latency target has not been demonstrated; run matched hosted stage-timing and load comparisons before changing resources.
- Quality scores rely on a same-model judge and limited source review. Independent domain validation, multilingual and multi-turn evaluation, and expanded abstention checks remain future work.
- The curated corpus is a saved snapshot, not a continuously refreshed medical knowledge base. Source freshness and clinical correctness are not established.

## Author and licensing

**Abdul Moiz** | [GitHub](https://github.com/moizishere-droid)

The original MedRAG project code and associated project documentation are licensed under the [MIT License](LICENSE). Third-party source documents, datasets, figures, dependencies and model weights retain their original terms and attribution; the MIT license does not grant additional rights to those materials. Check the providers' terms before reusing or redistributing them.
