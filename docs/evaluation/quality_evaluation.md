# RAG quality evaluation and release regression checks

This is a parallel evaluation path for the current MedRAG pipeline. The
historical 18-question `data/eval/ragas_test_set.json` and `results.json`
remain unchanged. Those earlier RAGAS scores used a different generation
model and are not a matched baseline for the new evaluation.

## Versioned 120-question benchmark

`data/eval/quality_benchmark_v1.json` is now the default evaluation dataset.
It contains 120 answerable, individually authored questions with 120 unique
source chunks. Each case has a reference answer, source category, topic,
source ID/title, chunk ID and exact supporting excerpt. All excerpts and source
identifiers were verified against the saved curated corpus on 2026-12-20.

| Source | Questions | Topic files represented | Distinct source IDs |
| --- | ---: | ---: | ---: |
| PubMed | 40 | 36 | 40 studies |
| openFDA | 40 | 34 | 40 labeled products |
| WHO | 40 | 24 | 18 documents |
| Total | 120 | 36 unique topics across sources | 98 |

The FDA topic files for anaemia in pregnancy and dengue contain no chunks;
no FDA cases were invented for those topics. WHO topic files can share the
same guideline, so 24 files do not imply 24 independent publications.
Source coverage and the exact number of cases, topics and distinct evidence
chunks are enforced by the dataset coverage contract. Reports also include
per-source metrics so that an overall mean cannot hide source-specific issues.

Questions test study outcomes, reported associations and limitations, drug
label indications and contraindications, guideline scope, evidence certainty,
public health implementation and monitoring. This is a corpus-grounded
benchmark, not independent clinical validation. It does not establish that
the archived sources are current; questions are framed around what the
particular documents say, not individualized medical recommendations.
Gold labels are not exhaustive; independently valid unlabeled passages may
also answer a question. All 120 are single-turn answerable cases, with
multilingual, multi-turn and multi-evidence assessment left for a future
separate benchmark.

## Preserved development seed and abstention challenges

`data/eval/quality_seed_v1.json` contains 12 source-linked answerable
questions (four each from PubMed, openFDA and WHO) plus three deliberately
fabricated-reference abstention challenges. Each positive case includes
a reference and actual chunk ID, topic, source and supporting excerpt.
The validator compares every excerpt with the local curated corpus. This
is a development seed, not an independently clinician-reviewed test set.
It remains useful for the three deliberately fabricated-reference
abstention challenges, which are not counted among the 120 answerable cases.
Some cases overlap with Phase 17 or the expanded benchmark; do not add
the counts as if all cases are independent.

## Metrics and limitations

- Gold-evidence group recall@5: fraction of annotated evidence groups
  represented among the returned five chunks. Alternate supporting chunks
  can be put in the same group. This is **not exhaustive corpus recall**.
- Known-gold precision@5: number of labeled relevant retrieved chunks
  divided by five. Other relevant chunks may be unlabeled. It is a
  conservative known-gold measure, not exhaustive clinical relevance.
- MRR@5: reciprocal rank of the first annotated relevant chunk (zero if none).
- Citation index validity: fraction of recognized numeric `[n]` citations
  that refer to one of the returned contexts. Citation presence is separately
  reported for answerable cases. Valid indices do not prove claim support.
- Optional RAGAS judge: faithfulness, answer relevancy and context precision,
  only for answerable cases. The original Phase 17 context-recall limitation
  still applies. Judge scores may vary and require manual calibration;
  they cannot establish factual or clinical correctness.
- Abstention challenge answers are retained for human review. No keyword
  heuristic claims to detect hallucinations or verify abstention quality.

## Offline checks (no credentials or paid calls)

From the repository root:

```powershell
python backend/scripts/run_quality_evaluation.py
```

This is also part of the GitHub CI workflow. To validate the original seed,
pass `--dataset data/eval/quality_seed_v1.json`. Offline evaluation of saved
predictions (JSON array with `id`, `retrieved_ids`, `answer`):

```powershell
python backend/scripts/run_quality_evaluation.py --predictions ci-reports/predictions.json --output ci-reports/quality_candidate.json
```

An explicitly chosen allowed drop can be used to compare against a saved,
matched baseline, e.g. `--baseline ci-reports/quality_baseline.json --max-drop
0.03`. This is an illustrative, not an approved release tolerance. Different
dataset hashes, case sets or metric sample counts cannot be compared. The
report is written to a new file and a failed comparison exits nonzero.
Automated recurring evaluations and release thresholds need a matched live
baseline, coverage review and budget approval; CI never sends paid requests.

## Local direct-pipeline evaluation (optional)

The single-turn direct-pipeline runner uses the existing generation model,
retrieval defaults and curated-only search. It never opts into private
uploads and uses exactly the retrieved passages for answer generation.
After explicit approval for the paid requests, opt in with:

```powershell
python backend/scripts/run_quality_evaluation.py --live --output ci-reports/quality_baseline.json
```

The default run evaluates all 120 questions and can incur substantial paid
embedding and generation usage. Optionally add `--judge-model <approved-model>`
for additional paid RAGAS scoring. The hosted benchmark below was run via
a separate budgeted runner instead. The local runner does not
benchmark the hosted UI, conversation memory, clinical accuracy or source
freshness. A separate manual or calibrated claim-support review is needed
before reporting factual correctness or hallucination rates.

2026-12-20 local verification: all 120 expanded benchmark questions and
all 15 development cases validated against the saved corpus; nine
deterministic unit tests passed. The final Docker integration run passed
all 62 tests (429 unit tests deselected), with 90.51% combined coverage
against an 85% gate. At that stage no paid evaluation calls had been made.

### Budgeted hosted evaluation (pilot, then continuation)

With the user-approved US$2 total ceiling, a separate one-off Modal job
uses the deployed configuration and existing cloud databases in read-only
curated-corpus mode. It neither redeploys the web app nor creates chats.
It uses the unchanged production GPT-5.6 Luna generation model; a separate
GPT-5.4 mini judge assigns 0, 0.5 or 1 to reference agreement, faithfulness,
relevance and citation support and provides a short rationale. These are
custom ordinal judge metrics, **not RAGAS scores or clinician validation**.
Gold excerpts are provided to the judge for reference agreement, not to
the answer generator. Retrieval metrics remain deterministic and unchanged.

Begin with one question per source:

```powershell
.\.modal-venv\Scripts\modal.exe run -m deploy.modal_quality_eval::main --max-cases 3 --api-budget 0.15
```

The ignored `ci-reports/quality_hosted_checkpoint.json` file preserves
completed batches, per-case outputs and estimated token usage. Review the
pilot's judgments and actual provider usage before approving continuation.
The cumulative API-charge estimate allows at most $1.50 (including a 25%
safety margin), reserving $0.50 of the total ceiling for Modal and other
overhead. The estimate uses standard published uncached token rates, checks
conservative input/output reservations before requests, counts reported
usage and retains a reservation for timed-out/failed requests. It is not
a provider billing or compute cap. Check actual billing/credits, including
Modal compute, before continuing. Never erase a checkpoint to bypass the
allowance; if a remote job fails without returning a checkpoint, reconcile
its charges before retrying. The planned full run, once the pilot and
remaining budget are checked, uses the same checkpoint with `--max-cases
120 --api-budget 1.50` and stops early if the allowance is insufficient.

Six additional offline tests cover budget reservation, usage reconciliation,
failed requests, pilot coverage, partial report status and score validation.
The completed live results are documented below.

Initial three-case pilot: retrieval embedding and the production answer
generation succeeded, but the GPT-5.4 mini judge request was denied by
the provider. Zero cases were fully judged; the conservative API spend
estimate of $0.0146 was retained (not an invoice). An explicit alternate
judge, GPT-5.6 Terra, is supported with its own token rates; use
`--judge-model gpt-5.6-terra` for both the pilot and continuation if it
passes the synthetic access/sanity check. No model switching is allowed
after any cases have been judged; a zero-case checkpoint can switch
judges while retaining prior cost and batch records.

The GPT-5.6 Terra access preflight was also denied. With no judged cases,
the user approved GPT-5.6 Luna explicitly as the fallback judge. It is
also the production generation model, so its rubric scores are labeled
as same-model self-evaluation, not independent judgment. Review a sample
against the verified excerpts separately. The cumulative conservative
estimate before the Luna pilot is $0.0297; prior reservations are retained.

The Luna pilot completed all three cases (one per source). Gold-group
recall@5 and MRR@5 were 2/3; known-gold precision@5 was 2/15. All three had
valid citation indices and citations present. The same-model judge gave
each of the four rubric scores 1.0, on just three cases. An additional
assistant review compared the responses and cited chunks with the local
corpus: both exact-gold hits supported the answers; the WHO case retrieved
`anemia in pregnancy_who_text_92` instead of its annotated chunk 27, but
chunk 92 contains the same selection and measurement recommendations.
The fixed benchmark labels were not changed. This illustrates why exact
known-gold recall is not exhaustive evidence recall. The cumulative API
estimate including previous denied-request reservations was $0.03387095;
this does not include the actual Modal compute bill.

## Final hosted benchmark results — 20 December 2026

All **120/120 cases** completed through the one-off Modal direct pipeline
using the same production GPT-5.6 Luna generation model (low reasoning),
hybrid dense/sparse retrieval, 20 reranker candidates, FP32 ONNX reranking
with two threads, and top five evidence chunks. No private uploads or chat
history were included and neither cloud data nor the web deployment was
modified. The dataset SHA256 is
`810fb53858deadc3d1a28d48259b3fea66d16241185feeaaf7128a8985b712dd`.
All 574 distinct returned chunk IDs were found in the local curated corpus.

The versioned, complete [per-case results](../../data/eval/quality_results_v1.json)
include the retrieved IDs, original answers, deterministic metrics, judge
scores and rationales, cost-estimate bookkeeping and review notes. A local
recalculation reproduced the saved aggregates exactly.

### Retrieval and citation metrics

| Source | Questions | Gold recall@5 | Known-gold precision@5 | MRR@5 | Citation validity | Citation presence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PubMed | 40 | 97.50% | 19.50% | 0.9625 | 100% | 100% |
| openFDA | 40 | 95.00% | 19.00% | 0.8083 | 100% | 100% |
| WHO | 40 | 67.50% | 13.50% | 0.4821 | 100% | 100% |
| **Overall** | **120** | **86.67%** | **17.33%** | **0.7510** | **100%** | **100%** |

104/120 cases retrieved their exact annotated evidence chunk. There is one
known-gold chunk per question, so known-gold precision@5 has a 20% maximum
under these labels; it must not be called exhaustive retrieval precision.
The 100% citation metrics establish only valid numbered references and
presence, not that every cited passage supports every claim.

### Answer quality (same-model judge, ordinal mean scores)

| Source | Reference agreement | Faithfulness | Relevance | Citation support |
| --- | ---: | ---: | ---: | ---: |
| PubMed | 97.50% | 100% | 97.50% | 98.75% |
| openFDA | 98.75% | 100% | 98.75% | 98.75% |
| WHO | 85.00% | 98.75% | 87.50% | 82.50% |
| **Overall** | **93.75%** | **99.58%** | **94.58%** | **93.33%** |

The judge awarded full reference-agreement credit to 112 answers, partial
credit to one and zero credit to seven. These are 0/0.5/1 rubric means,
not percentages of clinically correct answers. The same generation/judge
model risks shared biases; no independent clinician or independent judge
validated the benchmark. An honest abstention can score high in
faithfulness while failing reference agreement. These scores cannot be
directly compared with the historical 18-question RAGAS run.

### Failure analysis and source spot review

- Six of seven zero-reference-agreement cases came from WHO; one came from
  PubMed. Each lacked its annotated chunk in the top five, and the answer
  either abstained or did not provide the requested fact. This makes WHO
  retrieval and ranking the main improvement priority.
- One openFDA answer partially answered its question even though the gold
  chunk was retrieved (`openfda-020`); generation completeness is a
  separate issue from retrieval.
- Nine of the 16 exact-gold misses received full reference-agreement
  credit. An assistant spot review checked the relevant cited local
  chunks; all nine contained alternative evidence for the core reference
  answer. The underlying labels and reported metrics remain unchanged.
- The judge rationale for `who-030` incorrectly stated that citation [5]
  was absent, although the fifth retrieved chunk supports the core answer.
  This illustrates judge error and the importance of inspecting examples.
  Its original scores were retained rather than silently corrected.
- Citation support received full credit for 107, partial credit for 10,
  and zero for three cases. The source checks were limited in scope and
  were not a full independent assessment of all claims.

The total estimated API spend, including the 25% margin and failed
judge-access reservations, was **$0.179889525**. This is measured usage
with conservative accounting, not actual billed cost; Modal compute and
other provider charges remain separate. No further paid calls are needed
for this report. GitHub CI must verify the final revision after push.
