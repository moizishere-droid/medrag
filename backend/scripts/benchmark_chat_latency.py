"""Opt-in warm pipeline benchmark; writes only to medrag_chat_test.

Uses the current application model and reranker. Startup, browser and HTTP
transport are excluded; hosted end-to-end timing must be measured separately.
"""
import argparse
import json
import logging
import sys
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Allow paid embedding and generation requests')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/performance_benchmark_candidate.json',
                        help='Write a new benchmark file; historical baseline remains unchanged.')
    args = parser.parse_args()
    if not args.live:
        parser.error('This benchmark calls paid APIs. Pass --live to opt in.')
    import openai
    import psycopg2
    from neo4j import GraphDatabase
    from config.settings import settings
    from medrag.embeddings.qdrant_client import get_qdrant_client
    from medrag.memory import chat_memory as cm
    from medrag.memory.db import ensure_schema
    from medrag.retrieval.reranking import warmup_retrieval
    from medrag.generation.generation import DEFAULT_GENERATION_MODEL
    from medrag.generation.limits import MODEL_TIMEOUT_SECONDS

    rows, sessions = [], []
    conn = psycopg2.connect(host=settings.postgres_host, port=settings.postgres_port,
                           dbname='medrag_chat_test', user=settings.postgres_user,
                           password=settings.postgres_password, connect_timeout=10)
    assert conn.get_dsn_parameters()['dbname'] == 'medrag_chat_test'
    conn.autocommit = True
    ensure_schema(conn)
    qdrant = get_qdrant_client(settings.qdrant_url)
    client = openai.OpenAI(api_key=settings.openai_api_key, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
    driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))

    class Timings(logging.Handler):
        latest = ''
        retrieval = None
        def emit(self, record):
            if record.getMessage().startswith('Chat pipeline seconds'):
                self.latest = record.getMessage()
            elif record.getMessage().startswith(('Dense retrieval seconds', 'Sparse retrieval seconds', 'Reranking seconds')):
                self.retrieval.append(record.getMessage())

    handler = Timings()
    handler.retrieval = []
    logger = logging.getLogger('medrag.memory')
    retrieval_logger = logging.getLogger('medrag.retrieval')
    previous_level = logger.level
    previous_retrieval_level = retrieval_logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    retrieval_logger.setLevel(logging.INFO)
    retrieval_logger.addHandler(handler)
    try:
        warmup_retrieval()
        cm.get_all_known_drug_names(driver)
        for query in ['What is type 2 diabetes?', 'What is hypertension?', 'What is metformin used for?']:
            handler.retrieval = []
            sid = cm.create_session(conn, title='Latency benchmark')
            sessions.append(sid)
            started = perf_counter()
            first_text = []
            final_draft_first_text = []
            def observe(event):
                if event["type"] == "reset":
                    final_draft_first_text.clear()
                elif event["type"] == "delta" and event.get("text", "").strip():
                    if not first_text:
                        first_text.append(perf_counter() - started)
                    if not final_draft_first_text:
                        final_draft_first_text.append(perf_counter() - started)
            answer, results, _ = cm.generate_answer_with_memory(
                query, sid, conn, qdrant, client, neo4j_driver=driver, user_id=sid, on_event=observe)
            row = {'backend': settings.rerank_backend, 'model': DEFAULT_GENERATION_MODEL,
                   'reasoning_effort': settings.generation_reasoning_effort,
                   'rerank_threads': settings.rerank_threads,
                   'query': query, 'seconds': round(perf_counter() - started, 3),
                   'first_text_seconds': round(first_text[0], 3) if first_text else None,
                   'final_draft_first_text_seconds': round(final_draft_first_text[0], 3) if final_draft_first_text else None,
                   'stages': handler.latest,
                   'retrieval_stages': list(handler.retrieval),
                   'top_chunks': [r['payload']['chunk_id'] for r in results],
                   'answer_characters': len(answer)}
            rows.append(row)
            print(json.dumps(row), flush=True)
        output = {'measurement': 'warm direct streaming pipeline; excludes startup, HTTP and browser',
                  'samples': rows, 'maximum_seconds': max(row['seconds'] for row in rows),
                  'all_samples_within_four_seconds': all(row['seconds'] <= 4 for row in rows)}
        args.output.write_text(json.dumps(output, indent=2), encoding='utf-8')
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous_level)
        retrieval_logger.removeHandler(handler)
        retrieval_logger.setLevel(previous_retrieval_level)
        with conn.cursor() as cur:
            for sid in sessions:
                cur.execute('DELETE FROM sessions WHERE session_id = %s', (sid,))
        conn.close()
        driver.close()
        client.close()
        qdrant.close()


if __name__ == '__main__':
    main()
