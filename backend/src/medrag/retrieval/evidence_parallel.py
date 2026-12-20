"""Parallelize independent read-only evidence operations without ranking changes."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter


def collect_evidence(retrieve, enrich=None):
    def timed(operation):
        before = perf_counter()
        result = operation()
        return result, perf_counter() - before

    if enrich is None:
        results, retrieval_seconds = timed(retrieve)
        return results, "", retrieval_seconds, 0.0
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="medrag-evidence") as executor:
        retrieval_future = executor.submit(timed, retrieve)
        graph_future = executor.submit(timed, enrich)
        results, retrieval_seconds = retrieval_future.result()
        graph, graph_seconds = graph_future.result()
    return results, graph, retrieval_seconds, graph_seconds
