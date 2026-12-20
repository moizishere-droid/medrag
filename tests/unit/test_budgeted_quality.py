import unittest
from types import SimpleNamespace

from medrag.evaluation.budgeted_quality import (BudgetExceeded, CostMeter, balanced_order,
                                               report_completed, validate_judgment)


def case(key, source):
    return {"id": key, "question": "Question?", "answerability": "answerable", "reference": "Fact",
            "gold_evidence_groups": [[{"source": source, "topic": "topic", "chunk_id": key, "excerpt": "Fact"}]]}


class BudgetedQualityTests(unittest.TestCase):
    def test_refuses_unaffordable_request_before_api_call(self):
        meter = CostMeter(0.000001)
        with self.assertRaises(BudgetExceeded):
            meter.call(lambda **_: self.fail("Must not call provider"), model="gpt-5.4-mini",
                       messages=[], max_completion_tokens=384)
        self.assertEqual(meter.calls, 0)

    def test_usage_reconciles_conservative_reservation(self):
        meter = CostMeter(0.10)
        meter.call(lambda **_: SimpleNamespace(usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20)),
                   model="gpt-5.6-luna", messages=[], max_completion_tokens=1000)
        self.assertAlmostEqual(meter.spent, CostMeter.charge("gpt-5.6-luna", 100, 20))
        self.assertEqual(meter.usage["gpt-5.6-luna"]["calls"], 1)

    def test_failed_requests_retain_reservation(self):
        meter = CostMeter(0.10)
        def fail(**_):
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            meter.call(fail, model="text-embedding-3-small", input="question")
        self.assertGreater(meter.spent, 0)
        self.assertEqual(meter.calls, 1)

    def test_invalid_usage_does_not_free_reservation(self):
        meter = CostMeter(0.10)
        with self.assertRaises(RuntimeError):
            meter.call(lambda **_: SimpleNamespace(usage=None), model="gpt-5.6-luna",
                       messages=[], max_completion_tokens=1000)
        self.assertGreater(meter.spent, 0)

    def test_pilot_interleaves_sources_and_partial_report_is_not_complete(self):
        dataset = {"version": "v1", "cases": [case("p1", "pubmed"), case("p2", "pubmed"),
                                                case("o1", "openfda"), case("w1", "who")]}
        pilot = balanced_order(dataset)[:3]
        self.assertEqual({c["gold_evidence_groups"][0][0]["source"] for c in pilot}, {"pubmed", "openfda", "who"})
        judgment = {"reference_agreement": 1, "faithfulness": 0.5, "relevance": 1,
                    "citation_support": 0.5, "reason": "A partially supported claim."}
        rows = [{"id": c["id"], "answer": "Fact [1]", "retrieved_ids": [c["id"]], "judgment": judgment} for c in pilot]
        report = report_completed(dataset, "hash", rows, {})
        self.assertFalse(report["complete"])
        self.assertEqual(report["completed_cases"], 3)
        self.assertEqual(report["planned_cases"], 4)
        self.assertEqual(report["answer_judge"]["metrics"]["faithfulness"], {"mean": 0.5, "count": 3})

    def test_judge_validation_rejects_out_of_rubric_scores(self):
        with self.assertRaises(ValueError):
            validate_judgment({"reference_agreement": 0.3, "faithfulness": 1, "relevance": 1,
                               "citation_support": 1, "reason": "Invalid"})


if __name__ == "__main__":
    unittest.main()
