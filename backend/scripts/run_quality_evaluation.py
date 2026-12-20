"""Versioned curated-only quality evaluation; no paid calls without --live."""

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/src")]

from medrag.evaluation.quality_metrics import (CURATED_SOURCES, compare_reports, dataset_coverage,
                                               load_verified_dataset, make_report)


def run_live(dataset, judge_model=None):
    from config.settings import settings
    from medrag.embeddings.qdrant_client import get_qdrant_client
    from medrag.generation.generation import DEFAULT_GENERATION_MODEL, generate_answer
    from medrag.generation.limits import MODEL_TIMEOUT_SECONDS
    from medrag.retrieval.reranking import DEFAULT_CANDIDATE_POOL_SIZE, DEFAULT_TOP_N, search_with_reranking
    from medrag.evaluation.evaluation import run_ragas_evaluation
    from neo4j import GraphDatabase
    import openai

    if DEFAULT_TOP_N != 5:
        raise RuntimeError("This benchmark scores top five; update its version if top_n changes")
    predictions, judge_records = [], []
    config = {"generation_model": DEFAULT_GENERATION_MODEL,
              "reasoning_effort": settings.generation_reasoning_effort,
              "rerank_backend": settings.rerank_backend, "rerank_threads": settings.rerank_threads,
              "candidate_pool_size": DEFAULT_CANDIDATE_POOL_SIZE, "top_n": DEFAULT_TOP_N,
              "scope": "curated_only", "mode": "single_turn_direct_pipeline"}
    qdrant = get_qdrant_client(settings.qdrant_url)
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
    client = openai.OpenAI(api_key=settings.openai_api_key, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
    try:
        for case in dataset["cases"]:
            results = search_with_reranking(qdrant, case["question"], user_id=None,
                                            full_corpus_evaluation=False)
            for row in results:
                payload = row["payload"]
                if (payload.get("source") not in CURATED_SOURCES or payload.get("user_id")
                        or payload.get("upload_ready") is False):
                    raise RuntimeError("Unexpected private/unpublished retrieval; evaluation aborted")
            answer = generate_answer(case["question"], qdrant, client, neo4j_driver=driver,
                                     model=DEFAULT_GENERATION_MODEL, results=results)
            predictions.append({"id": case["id"], "retrieved_ids": [r["chunk_id"] for r in results],
                                "answer": answer})
            if case["answerability"] == "answerable":
                judge_records.append({"question": case["question"], "answer": answer,
                                      "contexts": [r["payload"]["raw_text"] for r in results],
                                      "ground_truth": case["reference"]})
            print(f"Evaluated {case['id']}", flush=True)
        judge = None
        if judge_model:
            df = run_ragas_evaluation(judge_records, settings.openai_api_key,
                                      judge_model=judge_model).to_pandas()
            if len(df) != len(judge_records):
                raise RuntimeError("Judge output did not cover all answerable cases")
            metrics = {}
            for name in ("faithfulness", "answer_relevancy", "context_precision"):
                values = [float(value) for value in df[name]]
                if not all(math.isfinite(value) and 0 <= value <= 1 for value in values):
                    raise RuntimeError(f"Invalid judge score: {name}")
                metrics[name] = {"mean": sum(values) / len(values), "count": len(values)}
            judge = {"model": judge_model, "answerable_cases_only": True, "metrics": metrics,
                     "note": "LLM-as-judge estimates; not clinical validation or deterministic gates"}
        return predictions, config, judge
    finally:
        qdrant.close()
        driver.close()
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/eval/quality_benchmark_v1.json")
    parser.add_argument("--corpus", type=Path, default=ROOT / "data/processed/chunks")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--predictions", type=Path, help="Offline JSON array: case id, ordered retrieved_ids, answer")
    mode.add_argument("--live", action="store_true", help="Authorize paid embeddings and answer generation")
    parser.add_argument("--judge-model", help="Optional paid RAGAS judge; requires --live")
    parser.add_argument("--output", type=Path, help="New report path, never overwrite a baseline")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--max-drop", type=float, help="Absolute score decline allowed against a matched baseline")
    args = parser.parse_args()
    if args.judge_model and not args.live:
        parser.error("--judge-model requires --live")
    if bool(args.baseline) != (args.max_drop is not None):
        parser.error("Supply both --baseline and --max-drop")
    if (args.live or args.predictions) and not args.output:
        parser.error("Scoring requires an explicit --output path")
    if args.output and args.output.exists():
        parser.error("Output already exists; choose a new report path")
    dataset, fingerprint = load_verified_dataset(args.dataset, args.corpus)
    print(f"Validated {len(dataset['cases'])} source-linked benchmark cases; SHA256 {fingerprint}")
    print(json.dumps(dataset_coverage(dataset), indent=2))
    if not (args.live or args.predictions):
        return
    judge = None
    if args.live:
        predictions, config, judge = run_live(dataset, args.judge_model)
    else:
        predictions = json.loads(args.predictions.read_text(encoding="utf-8"))
        config = {"mode": "offline_predictions"}
    report = make_report(dataset, fingerprint, predictions, configuration=config)
    report["created_at"] = datetime.now(timezone.utc).isoformat()
    if judge:
        report["ragas_judge"] = judge
    if args.baseline:
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        report["regression"] = compare_reports(baseline, report, args.max_drop)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False, allow_nan=False)
    print(json.dumps(report["aggregate"], indent=2))
    print(f"Report: {args.output}")
    if args.baseline and not report["regression"]["passed"]:
        raise SystemExit("Quality regression detected; review before release")


if __name__ == "__main__":
    main()
