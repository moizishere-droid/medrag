"""Offline FP32 reranker latency/quality comparison on fixed 20-candidate pools.

Run after the model has been cached. No paid API calls or database writes.
Thread counts on this computer are not equivalent to Modal vCPU allocations.
"""
import argparse
import json
import os
import re
import statistics
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend/src"))


def fixed_pool(topic):
    """Take a reproducible, diverse pool from the saved corpus, not from live search."""
    candidates = []
    seen = set()
    for source, count in (("pubmed", 7), ("openfda", 7), ("who", 6)):
        path = ROOT / "data/processed/chunks" / source / f"{topic}.jsonl"
        with path.open(encoding="utf-8") as handle:
            found = 0
            for line in handle:
                chunk = json.loads(line)
                if chunk["chunk_id"] in seen or re.search(r"\(cid:\d+\)", chunk["raw_text"]):
                    continue
                seen.add(chunk["chunk_id"])
                candidates.append(chunk)
                found += 1
                if found == count:
                    break
    if len(candidates) != 20:
        raise ValueError(f"Expected a fixed 20-candidate pool for {topic}.")
    return candidates


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", nargs="+", type=int, default=[1, 2, 4])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/reranker_latency_candidate.json")
    args = parser.parse_args()
    if args.repeats < 1 or any(t < 1 or t > 32 for t in args.threads):
        parser.error("Use positive repeats and thread counts between 1 and 32.")
    # Explicit offline mode: missing model files are a blocker, not a reason
    # to fetch a new model or call a provider unexpectedly.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import numpy as np
    from sentence_transformers import CrossEncoder
    from medrag.retrieval.onnx_reranker import OnnxReranker
    from medrag.retrieval.reranking import CROSS_ENCODER_MODEL

    prompts = (("What is type 2 diabetes?", "diabetes"),
               ("What is hypertension?", "hypertension"),
               ("What is metformin used for?", "diabetes"))
    cases = [(query, fixed_pool(topic)) for query, topic in prompts]
    encoder = CrossEncoder(CROSS_ENCODER_MODEL, device="cpu")
    baseline_scores, baseline_ids = {}, {}
    baseline = OnnxReranker(encoder, ROOT / ".medrag_cache", threads=2)

    def rank_ids(pool, scores):
        order = sorted(range(len(pool)), key=lambda idx: float(scores[idx]), reverse=True)
        return [pool[idx]["chunk_id"] for idx in order[:5]]

    for query, pool in cases:
        pairs = [(query, c["raw_text"]) for c in pool]
        baseline_scores[query] = baseline.predict(pairs)
        baseline_ids[query] = rank_ids(pool, baseline_scores[query])
    del baseline
    rows = []
    for threads in args.threads:
        reranker = OnnxReranker(encoder, ROOT / ".medrag_cache", threads=threads)
        for query, pool in cases:
            pairs = [(query, c["raw_text"]) for c in pool]
            reranker.predict(pairs)  # exclude first-use shape setup
            timings, scores = [], None
            matches, close = True, True
            for _ in range(args.repeats):
                started = perf_counter()
                scores = reranker.predict(pairs)
                timings.append(perf_counter() - started)
                matches &= rank_ids(pool, scores) == baseline_ids[query]
                close &= bool(np.allclose(scores, baseline_scores[query], rtol=1e-4, atol=1e-4))
            row = dict(threads=threads, query=query, samples_seconds=timings,
                       median_seconds=statistics.median(timings), top5_exact=matches,
                       scores_within_tolerance=close, top5_ids=rank_ids(pool, scores),
                       baseline_top5_ids=baseline_ids[query])
            rows.append(row)
            print(json.dumps(row), flush=True)
        del reranker
    result = {"measurement": "fixed-pool FP32 CPU reranking only; no live retrieval/generation",
              "baseline_threads": 2, "samples": rows,
              "all_rank_and_score_checks_pass": all(r["top5_exact"] and r["scores_within_tolerance"] for r in rows)}
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    if not result["all_rank_and_score_checks_pass"]:
        raise SystemExit("Quality parity checks failed; do not select the configuration.")


if __name__ == "__main__":
    main()
