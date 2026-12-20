"""Deterministic, source-linked RAG regression metrics (no external services)."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from statistics import mean


CURATED_SOURCES = {"pubmed", "openfda", "who"}
METRICS = ("gold_group_recall_at_5", "known_gold_precision_at_5", "mrr_at_5",
           "citation_index_validity", "answerable_citation_presence")


def _normalize(text):
    return " ".join(text.split())


def dataset_coverage(dataset):
    """Count case coverage without counting alternative chunks as extra questions."""
    sources, topics, chunks = Counter(), set(), set()
    cases = dataset["cases"]
    for case in cases:
        evidence = [item for group in case["gold_evidence_groups"] for item in group]
        sources.update({item["source"] for item in evidence})
        topics.update(item["topic"] for item in evidence)
        chunks.update(item["chunk_id"] for item in evidence)
    return {"case_count": len(cases),
            "answerable_count": sum(c["answerability"] == "answerable" for c in cases),
            "source_case_counts": dict(sorted(sources.items())),
            "distinct_topics": len(topics), "distinct_evidence_chunks": len(chunks)}


def load_verified_dataset(path, corpus_root):
    """Validate unique cases and each annotated excerpt against the saved corpus.

    Evidence groups represent distinct required facts. Within each group,
    alternate chunks can support the same fact. Labels are not exhaustive.
    """
    raw = Path(path).read_bytes()
    dataset = json.loads(raw)
    cases = dataset["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("A benchmark must contain cases")
    seen_ids, seen_questions, cache = set(), set(), {}
    for case in cases:
        case_id = case["id"]
        question = _normalize(case["question"]).casefold()
        if not case_id or not question or case_id in seen_ids or question in seen_questions:
            raise ValueError(f"Missing or duplicate case ID/question: {case_id}")
        seen_ids.add(case_id)
        seen_questions.add(question)
        groups = case["gold_evidence_groups"]
        if case["answerability"] not in {"answerable", "abstain_expected"}:
            raise ValueError(f"Unknown answerability: {case_id}")
        if bool(groups) != (case["answerability"] == "answerable"):
            raise ValueError(f"Evidence/answerability mismatch: {case_id}")
        if not _normalize(case["reference"]):
            raise ValueError(f"Missing reference: {case_id}")
        group_ids = set()
        for group in groups:
            if not group:
                raise ValueError(f"Empty gold group: {case_id}")
            for evidence in group:
                source, topic, chunk_id = (evidence[key] for key in ("source", "topic", "chunk_id"))
                if source not in CURATED_SOURCES or not re.fullmatch(r"[a-z0-9_'-]+", topic):
                    raise ValueError(f"Non-curated/invalid evidence location: {case_id}")
                if chunk_id in group_ids:
                    raise ValueError(f"Duplicate evidence chunk within case: {case_id}")
                group_ids.add(chunk_id)
                location = Path(corpus_root) / source / f"{topic}.jsonl"
                if location not in cache:
                    with location.open(encoding="utf-8") as handle:
                        cache[location] = {row["chunk_id"]: row for row in map(json.loads, handle)}
                actual = cache[location].get(chunk_id)
                excerpt = _normalize(evidence["excerpt"])
                if (not actual or actual.get("source") != source or not excerpt
                        or excerpt not in _normalize(actual["raw_text"])):
                    raise ValueError(f"Evidence excerpt mismatch: {case_id}, {chunk_id}")
                if "source_id" in evidence and evidence["source_id"] != actual["source_id"]:
                    raise ValueError(f"Evidence source ID mismatch: {case_id}, {chunk_id}")
                title = actual.get("metadata", {}).get("title", actual.get("source_id"))
                if "source_title" in evidence and evidence["source_title"] != title:
                    raise ValueError(f"Evidence source title mismatch: {case_id}, {chunk_id}")
    coverage = dataset_coverage(dataset)
    for key, expected in dataset.get("coverage_contract", {}).items():
        if key not in coverage or coverage[key] != expected:
            raise ValueError(f"Benchmark coverage mismatch: {key}; expected {expected}, got {coverage.get(key)}")
    return dataset, hashlib.sha256(raw).hexdigest()


def score_case(case, prediction):
    if prediction["id"] != case["id"]:
        raise ValueError("Prediction/case mismatch")
    retrieved = prediction["retrieved_ids"]
    if (not isinstance(retrieved, list) or len(retrieved) > 5
            or not all(isinstance(item, str) and item for item in retrieved)
            or len(set(retrieved)) != len(retrieved)):
        raise ValueError(f"Invalid top-five retrieval: {case['id']}")
    answer = prediction["answer"]
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError(f"Missing answer: {case['id']}")
    citation_ids = [int(n) for n in re.findall(r"\[(\d+)\]", answer)]
    invalid = [n for n in citation_ids if not 1 <= n <= len(retrieved)]
    groups = [{e["chunk_id"] for e in group} for group in case["gold_evidence_groups"]]
    scores = dict.fromkeys(METRICS)
    # No references in abstentions is neither perfect nor zero faithfulness.
    scores["citation_index_validity"] = ((len(citation_ids) - len(invalid)) / len(citation_ids)
                                           if citation_ids else None)
    if groups:
        union = set().union(*groups)
        ranks = [rank for rank, chunk_id in enumerate(retrieved, 1) if chunk_id in union]
        scores.update(gold_group_recall_at_5=sum(bool(g & set(retrieved)) for g in groups) / len(groups),
                      known_gold_precision_at_5=len(ranks) / 5,
                      mrr_at_5=1 / ranks[0] if ranks else 0.0,
                      answerable_citation_presence=float(bool(citation_ids) and not invalid))
    evidence = [item for group in case["gold_evidence_groups"] for item in group]
    return {"id": case["id"], "answerability": case["answerability"],
            "sources": sorted({item["source"] for item in evidence}),
            "topics": sorted({item["topic"] for item in evidence}),
            "retrieved_ids": retrieved, "invalid_citation_indices": invalid,
            "metrics": scores, "answer": answer}


def _aggregate(rows):
    aggregates = {}
    for metric in METRICS:
        values = [row["metrics"][metric] for row in rows if row["metrics"][metric] is not None]
        aggregates[metric] = {"mean": mean(values) if values else None, "count": len(values)}
    return aggregates


def make_report(dataset, fingerprint, predictions, *, configuration=None):
    cases = dataset["cases"]
    by_id = {row["id"]: row for row in predictions}
    if len(by_id) != len(predictions) or set(by_id) != {case["id"] for case in cases}:
        raise ValueError("Predictions must cover every benchmark case exactly once")
    rows = [score_case(case, by_id[case["id"]]) for case in cases]
    source_summaries = {source: _aggregate([row for row in rows if source in row["sources"]])
                        for source in sorted({s for row in rows for s in row["sources"]})}
    return {"dataset_version": dataset["version"], "dataset_sha256": fingerprint,
            "configuration": configuration or {}, "coverage": dataset_coverage(dataset),
            "aggregate": _aggregate(rows), "by_source": source_summaries, "per_case": rows}


def compare_reports(baseline, candidate, max_drop):
    """Compare matched snapshots only; changing the benchmark needs a new baseline."""
    if not 0 <= max_drop <= 1:
        raise ValueError("max_drop must be between zero and one")
    if baseline["dataset_sha256"] != candidate["dataset_sha256"]:
        raise ValueError("Cannot compare different benchmark versions")
    baseline_ids = [row["id"] for row in baseline["per_case"]]
    if baseline_ids != [row["id"] for row in candidate["per_case"]]:
        raise ValueError("Cannot compare different case sets or order")
    changes = {}
    for metric in METRICS:
        old, new = baseline["aggregate"][metric], candidate["aggregate"][metric]
        if old["count"] != new["count"]:
            raise ValueError(f"Metric coverage changed: {metric}")
        if old["mean"] is None or new["mean"] is None:
            continue
        delta = new["mean"] - old["mean"]
        changes[metric] = {"delta": delta, "passed": delta >= -max_drop - 1e-12}
    return {"max_absolute_drop": max_drop, "metrics": changes,
            "passed": bool(changes) and all(row["passed"] for row in changes.values())}
