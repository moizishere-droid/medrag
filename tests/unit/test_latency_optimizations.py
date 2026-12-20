"""Deterministic tests for the quality-preserving critical-path primitives."""
import unittest
from threading import Barrier
from medrag.retrieval.evidence_parallel import collect_evidence
from medrag.retrieval.query_cache import ExactEmbeddingCache


class ParallelEvidenceTests(unittest.TestCase):
    def test_evidence_runs_concurrently_and_preserves_exact_results(self):
        barrier = Barrier(2, timeout=3)
        ranked = [{"chunk_id": "a"}, {"chunk_id": "b"}, {"chunk_id": "c"}]
        graph = "Candidate graph evidence"
        def retrieve():
            barrier.wait()
            return ranked
        def enrich():
            barrier.wait()
            return graph
        results, facts, retrieval_seconds, graph_seconds = collect_evidence(retrieve, enrich)
        self.assertIs(results, ranked)
        self.assertEqual(facts, graph)
        self.assertGreaterEqual(retrieval_seconds, 0)
        self.assertGreaterEqual(graph_seconds, 0)

    def test_no_graph_uses_only_original_retrieval(self):
        results, graph, _, graph_seconds = collect_evidence(lambda: ["first", "second"])
        self.assertEqual(results, ["first", "second"])
        self.assertEqual(graph, "")
        self.assertEqual(graph_seconds, 0)

    def test_errors_propagate_instead_of_silently_removing_evidence(self):
        def error():
            raise RuntimeError("synthetic graph failure")
        with self.assertRaisesRegex(RuntimeError, "synthetic graph failure"):
            collect_evidence(lambda: ["evidence"], error)


class QueryCacheTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.calls = []
        self.cache = ExactEmbeddingCache(clock=lambda: self.now)

    def compute(self, text):
        self.calls.append(text)
        return [float(len(self.calls)), 2.0, 3.0]

    def embed(self, query="same", scope="chat-a", model="model-a", capacity=2, ttl=3):
        return self.cache.embed(scope=scope, model=model, query=query, compute=self.compute,
                                capacity=capacity, ttl=ttl)

    def test_exact_repeat_preserves_vector_without_provider_call(self):
        first = self.embed()
        first[0] = -1
        self.assertEqual(self.embed(), [1.0, 2.0, 3.0])
        self.assertEqual(self.calls, ["same"])
        self.assertNotIn("same", repr(list(self.cache.entries)))

    def test_no_sharing_between_chats_queries_or_models(self):
        self.embed()
        self.embed(scope="chat-b")
        self.embed(query="Same", scope="chat-b")
        self.embed(query="Same", scope="chat-b", model="model-b")
        self.assertEqual(len(self.calls), 4)

    def test_expiry_is_absolute_even_after_hit(self):
        self.embed()
        self.now = 2
        self.embed()
        self.assertEqual(len(self.calls), 1)
        self.now = 3
        self.embed()
        self.assertEqual(len(self.calls), 2)

    def test_disabled_or_unscoped_cache_does_not_reuse(self):
        self.embed(capacity=0)
        self.embed(capacity=0)
        self.embed(scope=None)
        self.embed(scope=None)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(len(self.cache.entries), 0)

    def test_bounded_lru(self):
        for query in ("one", "two", "three"):
            self.embed(query)
        self.assertEqual(len(self.cache.entries), 2)
        self.embed("one")
        self.assertEqual(len(self.calls), 4)


if __name__ == "__main__":
    unittest.main()
