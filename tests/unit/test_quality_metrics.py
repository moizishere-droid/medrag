import copy
import json
import tempfile
import unittest
from pathlib import Path

from medrag.evaluation.quality_metrics import compare_reports, dataset_coverage, load_verified_dataset, make_report, score_case


def evidence(chunk_id, excerpt="source fact"):
    return {"source": "pubmed", "topic": "example", "chunk_id": chunk_id, "excerpt": excerpt}


def positive_case():
    return {"id": "a", "question": "What was observed?", "answerability": "answerable",
            "reference": "A synthetic fact", "gold_evidence_groups": [[evidence("g1"), evidence("g2")], [evidence("g3")]]}


def negative_case():
    return {"id": "b", "question": "What does this fictitious reference say?",
            "answerability": "abstain_expected", "reference": "Do not invent a source", "gold_evidence_groups": []}


class QualityMetricTests(unittest.TestCase):
    def test_recall_counts_alternative_chunks_as_one_fact_and_precision_is_known_gold_only(self):
        score = score_case(positive_case(), {"id": "a", "retrieved_ids": ["x", "g1", "g2", "y"], "answer": "A fact [2]."})
        self.assertEqual(score["metrics"]["gold_group_recall_at_5"], 0.5)
        self.assertEqual(score["metrics"]["known_gold_precision_at_5"], 0.4)
        self.assertEqual(score["metrics"]["mrr_at_5"], 0.5)
        self.assertEqual(score["metrics"]["citation_index_validity"], 1.0)

    def test_out_of_range_citations_are_detected_but_not_claim_support(self):
        row = score_case(positive_case(), {"id": "a", "retrieved_ids": ["g3"], "answer": "Claim [1][0][2]."})
        self.assertEqual(row["invalid_citation_indices"], [0, 2])
        self.assertAlmostEqual(row["metrics"]["citation_index_validity"], 1/3)
        self.assertEqual(row["metrics"]["answerable_citation_presence"], 0.0)

    def test_abstention_is_not_reported_as_perfect_retrieval_or_faithfulness(self):
        result = score_case(negative_case(), {"id": "b", "retrieved_ids": [], "answer": "No evidence."})
        self.assertTrue(all(value is None for value in result["metrics"].values()))

    def test_reject_missing_predictions_duplicate_retrieval_and_blank_answer(self):
        dataset = {"version": "v", "cases": [positive_case()]}
        with self.assertRaises(ValueError):
            make_report(dataset, "hash", [])
        for ids, answer in [(["g1", "g1"], "OK"), (["g1"], " ")]:
            with self.subTest(ids=ids, answer=answer), self.assertRaises(ValueError):
                score_case(positive_case(), {"id": "a", "retrieved_ids": ids, "answer": answer})

    def test_comparison_fails_for_regression_and_rejects_unmatched_dataset(self):
        dataset = {"version": "v", "cases": [positive_case()]}
        baseline = make_report(dataset, "hash", [{"id": "a", "retrieved_ids": ["g1", "g3"], "answer": "Fact [1]."}])
        candidate = make_report(dataset, "hash", [{"id": "a", "retrieved_ids": ["x", "g3"], "answer": "Fact [1]."}])
        self.assertFalse(compare_reports(baseline, candidate, 0.05)["passed"])
        self.assertTrue(compare_reports(baseline, baseline, 0.0)["passed"])
        candidate["dataset_sha256"] = "other"
        with self.assertRaises(ValueError):
            compare_reports(baseline, candidate, 0.05)

    def test_validator_checks_source_id_excerpt_and_duplicate_cases(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "pubmed").mkdir()
            (root / "pubmed/example.jsonl").write_text("\n".join(json.dumps({"chunk_id": key, "source": "pubmed", "raw_text": "Some source fact here."}) for key in ("g1", "g2", "g3")), encoding="utf-8")
            path = root / "data.json"
            dataset = {"version": "v1", "cases": [positive_case(), negative_case()]}
            path.write_text(json.dumps(dataset), encoding="utf-8")
            loaded, digest = load_verified_dataset(path, root)
            self.assertEqual(len(loaded["cases"]), 2)
            self.assertEqual(len(digest), 64)
            invalid = copy.deepcopy(dataset)
            invalid["cases"][0]["gold_evidence_groups"][0][0]["excerpt"] = "not present in the source"
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_verified_dataset(path, root)
            dataset["cases"].append(positive_case())
            path.write_text(json.dumps(dataset), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate case"):
                load_verified_dataset(path, root)

    def test_coverage_counts_cases_not_alternate_chunks(self):
        dataset = {"version": "v1", "cases": [positive_case(), negative_case()]}
        self.assertEqual(dataset_coverage(dataset), {"case_count": 2, "answerable_count": 1,
            "source_case_counts": {"pubmed": 1}, "distinct_topics": 1, "distinct_evidence_chunks": 3})

    def test_per_source_metrics_do_not_mix_abstention_cases(self):
        dataset = {"version": "v", "cases": [positive_case(), negative_case()]}
        report = make_report(dataset, "hash", [
            {"id": "a", "retrieved_ids": ["g1", "g3"], "answer": "Fact [1]."},
            {"id": "b", "retrieved_ids": [], "answer": "No evidence."},
        ])
        self.assertEqual(report["by_source"]["pubmed"]["gold_group_recall_at_5"], {"mean": 1.0, "count": 1})
        self.assertNotIn("who", report["by_source"])

    def test_validator_enforces_coverage_contract(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "data.json"
            dataset = {"version": "v1", "cases": [negative_case()], "coverage_contract": {"case_count": 120}}
            path.write_text(json.dumps(dataset), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Benchmark coverage mismatch"):
                load_verified_dataset(path, root)


if __name__ == "__main__":
    unittest.main()
