"""One-off, curated-only hosted evaluation; modal run, NOT modal deploy."""

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import modal

from deploy.modal_app import ROOT, cache, image, secret

sys.path.insert(0, str(ROOT / "backend/src"))
from medrag.evaluation.budgeted_quality import (CostMeter, JUDGE_MODEL, JUDGE_MODELS, balanced_order,
    judge_answer, report_completed)
from medrag.evaluation.quality_metrics import CURATED_SOURCES, load_verified_dataset, score_case

app = modal.App("medrag-quality-eval")


@app.function(image=image, secrets=[secret], volumes={"/cache": cache}, cpu=1,
              memory=4096, max_containers=1, timeout=600)
def evaluate_batch(cases: list, allowance: float, judge_model: str, check_judge: bool):
    from unittest.mock import patch
    from config.settings import settings
    from modal_config import validate_modal_environment
    from medrag.embeddings.qdrant_client import get_qdrant_client, TEXT_COLLECTION
    from medrag.generation.generation import DEFAULT_GENERATION_MODEL, format_context, generate_answer
    from medrag.generation.limits import EMBEDDING_TIMEOUT_SECONDS, MODEL_TIMEOUT_SECONDS
    from medrag.retrieval.reranking import DEFAULT_CANDIDATE_POOL_SIZE, DEFAULT_TOP_N, search_with_reranking
    from neo4j import GraphDatabase
    import openai

    validate_modal_environment(os.environ)
    if not 0 < allowance <= 1.50 or not 1 <= len(cases) <= 3 or judge_model not in JUDGE_MODELS:
        raise ValueError("Invalid evaluation batch or allowance")
    if DEFAULT_GENERATION_MODEL != "gpt-5.6-luna" or DEFAULT_TOP_N != 5 or DEFAULT_CANDIDATE_POOL_SIZE != 20:
        raise RuntimeError("Production configuration changed; review the evaluation budget")
    if settings.rerank_backend != "onnx" or settings.rerank_threads != 2:
        raise RuntimeError("Match deployed ONNX 2-thread configuration")
    meter = CostMeter(allowance)
    rows = []
    error = None
    configuration = {"generation_model": DEFAULT_GENERATION_MODEL,
        "reasoning_effort": settings.generation_reasoning_effort,
        "top_n": DEFAULT_TOP_N, "candidate_pool_size": DEFAULT_CANDIDATE_POOL_SIZE,
        "rerank_backend": settings.rerank_backend, "rerank_threads": settings.rerank_threads,
        "scope": "curated_only", "mode": "modal_single_turn_direct_pipeline", "judge_model": judge_model}
    qdrant = get_qdrant_client(settings.qdrant_url)
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    generation_client = openai.OpenAI(api_key=settings.openai_api_key, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
    embedding_client = openai.OpenAI(api_key=settings.openai_api_key, timeout=EMBEDDING_TIMEOUT_SECONDS, max_retries=0)
    stage = "cloud_readiness"
    try:
        # Read-only preflight; no collection creation, chat persistence or ingestion.
        if not qdrant.collection_exists(TEXT_COLLECTION):
            raise RuntimeError("Hosted text collection not found")
        driver.verify_connectivity()
        if check_judge:
            stage = "judge_access_preflight"
            sample = {"question": "What color is the sample card?", "reference": "Blue",
                      "gold_evidence_groups": [[{"excerpt": "The sample card is blue."}]]}
            result = judge_answer(meter.wrap(generation_client), sample, "Blue [1].",
                                  "[1] The sample card is blue.", model=judge_model)
            if result["reference_agreement"] != 1 or result["citation_support"] != 1:
                raise RuntimeError("Judge failed simple synthetic calibration")
            print(f"Judge access and synthetic sanity check passed: {judge_model}", flush=True)
        with patch("medrag.retrieval.hybrid_search.get_openai_client", return_value=meter.wrap(embedding_client)):
            for case in cases:
                stage = "retrieval"
                result = search_with_reranking(qdrant, case["question"], user_id=None, full_corpus_evaluation=False)
                for row in result:
                    payload = row["payload"]
                    if (payload.get("source") not in CURATED_SOURCES or payload.get("user_id")
                            or payload.get("upload_ready") is False):
                        raise RuntimeError("Unexpected private/unpublished evidence")
                stage = "generation"
                answer = generate_answer(case["question"], qdrant, meter.wrap(generation_client),
                                         neo4j_driver=driver, results=result)
                prediction = {"id": case["id"], "retrieved_ids": [r["chunk_id"] for r in result], "answer": answer}
                score_case(case, prediction)
                stage = "answer_judgment"
                prediction["judgment"] = judge_answer(meter.wrap(generation_client), case, answer, format_context(result), model=judge_model)
                rows.append(prediction)
                print(f"Evaluated {case['id']}", flush=True)
    except Exception as exc:
        # Preserve completed cases and conservatively reserved costs even on failure;
        # do not print request details, credentials or private documents.
        error = f"{stage}: {type(exc).__name__}"
    finally:
        qdrant.close()
        driver.close()
        generation_client.close()
        embedding_client.close()
    return {"rows": rows, "api_cost_with_margin": meter.spent, "usage": dict(meter.usage),
            "calls_attempted": meter.calls, "configuration": configuration, "error": error}


@app.local_entrypoint()
def main(max_cases: int = 3, api_budget: float = 0.15, output: str = "ci-reports/quality_hosted_checkpoint.json",
         judge_model: str = JUDGE_MODEL):
    """Pilot first; continuation reuses the same checkpoint and cumulative API allowance."""
    if not 1 <= max_cases <= 120 or not 0 < api_budget <= 1.50 or judge_model not in JUDGE_MODELS:
        raise ValueError("Allowed 1–120 cases and a cumulative API allowance <= $1.50")
    dataset, fingerprint = load_verified_dataset(ROOT / "data/eval/quality_benchmark_v1.json", ROOT / "data/processed/chunks")
    ordered = balanced_order(dataset)
    output_path = Path(output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    state = {"dataset_sha256": fingerprint, "rows": [], "api_cost_with_margin": 0.0, "batches": [], "configuration": None}
    if output_path.exists():
        state = json.loads(output_path.read_text(encoding="utf-8"))
        if state["dataset_sha256"] != fingerprint:
            raise ValueError("Checkpoint dataset differs from this benchmark")
        if state["configuration"]:
            for batch in state["batches"]:
                batch.setdefault("judge_model", state["configuration"]["judge_model"])
    if state["api_cost_with_margin"] >= api_budget or len(state["rows"]) > max_cases:
        raise ValueError("Cumulative budget or target below prior recorded progress")
    if state["rows"]:
        if state["configuration"]["judge_model"] != judge_model:
            raise ValueError("Cannot change judge model after scoring cases")
        report_completed(dataset, fingerprint, state["rows"], state["configuration"])
    prior_ids = {row["id"] for row in state["rows"]}
    pending = [case for case in ordered if case["id"] not in prior_ids][:max_cases - len(prior_ids)]
    for start in range(0, len(pending), 3):
        result = evaluate_batch.remote(pending[start:start + 3], api_budget - state["api_cost_with_margin"],
                                       judge_model, not state["rows"])
        if state["rows"] and state["configuration"] and result["configuration"] != state["configuration"]:
            raise RuntimeError("Hosted evaluation configuration has changed; do not mix reports")
        state["configuration"] = result["configuration"]
        state["api_cost_with_margin"] += result["api_cost_with_margin"]
        state["rows"].extend(result["rows"])
        state["batches"].append({**{key: result[key] for key in ("api_cost_with_margin", "usage", "calls_attempted", "error")},
                                 "judge_model": judge_model})
        state["updated_at"] = datetime.now(timezone.utc).isoformat()
        state["report"] = report_completed(dataset, fingerprint, state["rows"], state["configuration"])
        temporary = output_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        temporary.replace(output_path)
        print(f"Completed {len(state['rows'])}/{len(dataset['cases'])}; estimated API spend with margin: ${state['api_cost_with_margin']:.4f}", flush=True)
        if result["error"]:
            print(f"Stopped after {result['error']}; checkpoint retained. Check provider usage before resuming.", flush=True)
            break
    if state["rows"]:
        report = report_completed(dataset, fingerprint, state["rows"], state["configuration"])
        print(json.dumps({"complete": report["complete"], "retrieval": report["aggregate"],
                          "answer_judge": report["answer_judge"]["metrics"]}, indent=2))
    print(f"Checkpoint: {output_path}")
