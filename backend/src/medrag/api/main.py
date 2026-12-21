"""
FastAPI application: exposes the MedRAG pipeline (hybrid retrieval,
reranking, generation, citations, knowledge graph, chat memory) as an
HTTP API.

Backend clients (Qdrant, Neo4j, OpenAI) are created once at startup via
the lifespan context manager and stored on app.state, not recreated
per-request - this avoids the cost and waste of e.g. opening a fresh
Neo4j driver connection on every single API call.

Authentication is required by default: revocable bearer tokens, account-owned
sessions and shared database-backed request limits protect private routes.
Disabling authentication is supported only for local development clients.

Isolation model (revised): uploaded documents are scoped to the
session_id they were uploaded in, not a separate user_id concept. A
session's own uploads are visible only within that same session;
opening a new session starts with no access to any prior session's
uploads. This is a deliberate simplification over an earlier
multi-session-per-user design - see docs/phases/phase19_report.md for the
full history of that design change.

Concurrency: synchronous routes run in FastAPI worker threads. The async
upload route offloads database checks, extraction, chunking and indexing
to worker threads. Each request checks out a distinct pooled PostgreSQL
connection; pool exhaustion returns a temporary-unavailable response.
"""

import sys
from contextlib import contextmanager, ExitStack
from pathlib import Path


def find_project_root(marker: str = "backend", start: Path = None) -> Path:
    """Walk upward from this file's location until a folder containing
    `marker` is found. main.py can be launched several different ways
    (uvicorn with --app-dir, imported as a package by TestClient, run
    directly) with different working directories and different default
    sys.path entries each time - none of them reliably include
    backend/ itself, which is where config/ (a plain folder, not an
    installed package) lives. This must run and modify sys.path BEFORE
    any `from config...` import below, not after - the exact ordering
    mistake that caused this to fail under uvicorn --app-dir despite
    working fine under TestClient (which happened to already have
    backend/ on sys.path from the verify script's own setup)."""
    current = (start or Path(__file__).resolve()).parent
    for candidate in [current, *current.parents]:
        if (candidate / marker).is_dir():
            return candidate
    raise RuntimeError(f"Could not find a '{marker}' folder above {current}")


PROJECT_ROOT = find_project_root()
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

import logging
import uuid
from time import perf_counter
from contextlib import asynccontextmanager

import openai
from psycopg2 import OperationalError, InterfaceError
from psycopg2.pool import PoolError
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File, Depends
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from psycopg2.errors import UniqueViolation
from medrag.api import auth, email_verification
from medrag.api.streaming import chat_stream_response
from fastapi.middleware.cors import CORSMiddleware
from neo4j import GraphDatabase
from starlette.concurrency import run_in_threadpool

from config.settings import settings
from medrag.embeddings.qdrant_client import get_qdrant_client
from medrag.memory.db import get_postgres_pool, ensure_schema_via_pool, session_operation, transaction
from medrag.retrieval.reranking import warmup_retrieval
from medrag.generation.language import AnswerLanguageError
from medrag.generation.limits import MODEL_TIMEOUT_SECONDS
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse
from medrag.citations.visuals import get_visual_catalog, attach_source_visuals, revalidate_saved_visuals
from medrag.memory.chat_memory import (
    create_session,
    get_session_history,
    list_sessions,
    session_exists,
    generate_answer_with_memory,
    update_message_citations,
    title_session_from_first_query,
)
from medrag.citations.citations import build_who_source_url_lookup, build_citations

from medrag.ingestion.user_upload import (
    validate_upload_size,
    extract_text_from_pdf,
    chunk_user_upload,
    embed_and_upsert_upload_chunks,
    UploadTooLargeError,
    UploadExtractionError,
)
from medrag.ingestion import user_upload

from medrag.api.models import (
    CreateSessionRequest,
    CreateSessionResponse,
    SessionHistoryResponse,
    MessageOut,
    ChatRequest,
    ChatResponse,
    HealthResponse,
    DependencyStatus,
    SessionListResponse,
    UploadDocumentResponse,
    Credentials,
    RegistrationCredentials,
    VerificationRequest,
    VerificationPending,
    TokenResponse,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("medrag.api")


@contextmanager
def get_conn(app: FastAPI):
    """Check out one connection from the pool for the duration of a
    single request, and always return it - even if the request raises.
    Replaces the old pattern of reaching for one shared, long-lived
    app.state.pg_conn directly."""
    pool = app.state.pg_pool
    for attempt in range(2):
        try:
            conn = pool.getconn()
        except PoolError as exc:
            raise HTTPException(status_code=503, detail="Database is busy. Please retry.", headers={"Retry-After": "1"}) from exc
        try:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            break
        except (OperationalError, InterfaceError):
            pool.putconn(conn, close=True)
            if attempt == 1:
                raise
    discard = False
    try:
        yield conn
    except (OperationalError, InterfaceError):
        discard = True
        raise
    finally:
        if discard:
            pool.putconn(conn, close=True)
        else:
            pool.putconn(conn)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with ExitStack() as resources:
        logger.info("Starting up - connecting to backend services...")

        app.state.qdrant_client = get_qdrant_client(settings.qdrant_url or "http://localhost:6333")
        resources.callback(getattr(app.state.qdrant_client, "close", lambda: None))
        app.state.qdrant_client.get_collections()  # fail fast if unreachable
        logger.info("  Qdrant connected")

        app.state.neo4j_driver = GraphDatabase.driver(
            settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password)
        )
        resources.callback(app.state.neo4j_driver.close)
        app.state.neo4j_driver.verify_connectivity()
        logger.info("  Neo4j connected")

        app.state.pg_pool = get_postgres_pool(
            settings.postgres_host, settings.postgres_port,
            settings.postgres_db, settings.postgres_user, settings.postgres_password,
        )
        resources.callback(app.state.pg_pool.closeall)
        ensure_schema_via_pool(app.state.pg_pool)
        logger.info("  Postgres connected (pool ready)")

        app.state.openai_client = openai.OpenAI(api_key=settings.openai_api_key, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0)
        resources.callback(getattr(app.state.openai_client, "close", lambda: None))
        logger.info("  OpenAI client ready")

        who_raw_dir = str(PROJECT_ROOT / "data" / "raw" / "who")
        app.state.who_source_urls = build_who_source_url_lookup(who_raw_dir)
        logger.info(f"  Loaded {len(app.state.who_source_urls)} WHO source URLs")

        if settings.retrieval_warmup:
            logger.info("  Warming retrieval models before serving requests...")
            await run_in_threadpool(warmup_retrieval)
            logger.info("  Retrieval models ready")

        yield



app = FastAPI(title="MedRAG API", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic's default error objects may echo input values, including
    # rejected passwords or confirmation tokens. Never return those values.
    if request.url.path.rstrip("/").endswith(("/auth/register", "/auth/login", "/auth/resend", "/auth/verify-email")):
        return JSONResponse(status_code=422, content={"detail": "Invalid account details. Check the entered values and try again."})
    return await request_validation_exception_handler(request, exc)


@app.exception_handler(AnswerLanguageError)
async def answer_language_error(request, exc):
    return JSONResponse(status_code=502, content={"detail": str(exc)})

@app.exception_handler(openai.APIError)
async def answer_service_error(request, exc):
    logger.warning(
        "Answer provider failed: type=%s status=%s code=%s request_id=%s",
        type(exc).__name__,
        getattr(exc, "status_code", None),
        getattr(exc, "code", None),
        getattr(exc, "request_id", None),
    )
    timeout = isinstance(exc, openai.APITimeoutError)
    detail = "The answer service timed out. Please try again." if timeout else "The answer service is temporarily unavailable. Please try again later."
    return JSONResponse(status_code=504 if timeout else 503, content={"detail": detail})


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_identity(request: Request):
    if not settings.auth_required:
        if request.client and request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient", "test", "testserver"}:
            raise HTTPException(status_code=403, detail="Local-only mode rejects remote clients.")
        return None
    with get_conn(request.app) as conn:
        host = request.client.host if request.client else "unknown"
        auth.rate_limit(conn, f"api-ip:{host}", 120)
        authorization = request.headers.get("Authorization")
        if not authorization and request.cookies.get(auth.SESSION_COOKIE):
            origin = request.headers.get("Origin")
            if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in settings.cors_origins:
                raise HTTPException(status_code=403, detail="Untrusted browser origin.")
            authorization = f"Bearer {request.cookies[auth.SESSION_COOKIE]}"
        identity = auth.token_owner(conn, authorization)
        path = request.url.path
        root = request.scope.get("root_path", "").rstrip("/")
        if root and path.startswith(root + "/"):
            path = path[len(root):]
        upload_write = request.method == "POST" and path.endswith("/documents")
        budget = 10 if path == "/chat" else 5 if upload_write else 120
        group = "chat" if path == "/chat" else "upload" if upload_write else "read"
        auth.rate_limit(conn, f"{group}:{identity}", budget)
        return identity


def check_owned_session(conn, session_id, identity):
    exists = session_exists(conn, session_id) if identity is None else auth.owns_session(conn, session_id, identity)
    if not exists:
        raise HTTPException(status_code=404, detail="Session not found")


@app.get("/auth/config")
def auth_config():
    return {"required": settings.auth_required}


def send_verification_email(email, token):
    try:
        email_verification.send_confirmation(settings, email, token)
    except Exception as exc:
        # SMTP exceptions may include addresses or other private details.
        logger.warning("Confirmation delivery failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Confirmation email could not be sent. Please try again later.") from None


def require_email_delivery():
    if not email_verification.configured(settings):
        raise HTTPException(status_code=503, detail="New account registration is temporarily unavailable because email delivery is not configured.")


@app.post("/auth/register", response_model=VerificationPending, status_code=202)
def register(payload: RegistrationCredentials, request: Request):
    with get_conn(request.app) as conn:
        auth.rate_limit(conn, f"login:{request.client.host if request.client else 'unknown'}", 5)
        require_email_delivery()
        digest = auth.password_hash(payload.password)
        try:
            # If SMTP fails, roll back so a failed registration does not consume
            # the username/email or produce an account that cannot be confirmed.
            with transaction(conn):
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO accounts (username, email, password_hash) VALUES (%s, %s, %s) RETURNING user_id",
                                (payload.username, payload.email, digest))
                    user_id = cur.fetchone()[0]
                token = auth.replace_verification_token(conn, user_id, settings.email_verification_hours)
                send_verification_email(payload.email, token)
        except UniqueViolation as exc:
            raise HTTPException(status_code=409, detail="Username or email is already in use.") from exc
    return VerificationPending()


@app.get("/auth/verify-email", response_class=HTMLResponse)
def verification_page():
    return HTMLResponse(email_verification.confirmation_page(settings), headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    })


@app.post("/auth/verify-email")
def verify_email(payload: VerificationRequest, request: Request, response: Response):
    with get_conn(request.app) as conn:
        auth.rate_limit(conn, f"verify:{request.client.host if request.client else 'unknown'}", 20)
        with transaction(conn):
            user_id = auth.confirm_email(conn, payload.token)
            if user_id is None:
                raise HTTPException(status_code=400, detail="This confirmation link is invalid, expired or already used. Log in if already confirmed, or request a new email.")
            # Activation and session issuance commit together. A replay cannot
            # obtain another login token after the confirmation was consumed.
            token = auth.issue_token(conn, user_id, settings.auth_token_hours)
    auth.set_session_cookie(response, token, settings.auth_token_hours, settings.auth_cookie_secure)
    response.headers["Cache-Control"] = "no-store"
    return {"status": "verified"}


def lookup_account(conn, identifier, *, lock=False):
    with conn.cursor() as cur:
        column = "lower(email)" if "@" in identifier else "username"
        cur.execute(f"SELECT user_id, password_hash, email, email_verified_at FROM accounts WHERE {column} = %s"
                    + (" FOR UPDATE" if lock else ""), (identifier,))
        return cur.fetchone()


def check_password(row, password):
    # Hash unknown-account attempts too, avoiding an obvious timing shortcut.
    return auth.password_matches(password, row[1]) if row else bool(auth.password_hash(password)) and False


@app.post("/auth/resend", response_model=VerificationPending, status_code=202)
def resend_confirmation(payload: Credentials, request: Request):
    with get_conn(request.app) as conn:
        auth.rate_limit(conn, f"resend:{request.client.host if request.client else 'unknown'}", 3)
        require_email_delivery()
        # Check the password and rate limit before opening the transaction.
        row = lookup_account(conn, payload.username)
        if not check_password(row, payload.password):
            raise HTTPException(status_code=401, detail="Incorrect username/email or password.")
        auth.rate_limit(conn, f"resend-account:{row[0]}", 1)
        with transaction(conn):
            row = lookup_account(conn, payload.username, lock=True)
            if not row or not row[2] or row[3] is not None:
                raise HTTPException(status_code=409, detail="No pending email confirmation for this account. Please log in.")
            token = auth.replace_verification_token(conn, row[0], settings.email_verification_hours)
            send_verification_email(row[2], token)
    return VerificationPending()


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: Credentials, request: Request, response: Response):
    with get_conn(request.app) as conn:
        auth.rate_limit(conn, f"login:{request.client.host if request.client else 'unknown'}", 5)
        row = lookup_account(conn, payload.username)
        if not check_password(row, payload.password):
            raise HTTPException(status_code=401, detail="Incorrect username/email or password.")
        if row[2] is not None and row[3] is None:
            raise HTTPException(status_code=403, detail="Confirm your email before logging in. Check your inbox or request a new confirmation email.")
        token = auth.issue_token(conn, row[0], settings.auth_token_hours)
        auth.set_session_cookie(response, token, settings.auth_token_hours, settings.auth_cookie_secure)
        return TokenResponse(access_token=token)


@app.post("/auth/logout")
def logout(request: Request, response: Response, identity=Depends(get_identity)):
    import hashlib
    token = auth.request_token(request)
    with get_conn(request.app) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM auth_tokens WHERE token_hash = %s", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(auth.SESSION_COOKIE, path="/", secure=settings.auth_cookie_secure, httponly=True, samesite="lax")
    return {"status": "signed_out"}


@app.get("/health", response_model=HealthResponse)
def health(request: Request, response: Response):
    """Checks each backend dependency individually rather than
    returning a bare boolean - distinguishes 'the app process is
    running' from 'the app can actually serve a real request', which
    matters once Phase 22/23 deployment needs to tell those apart."""
    state = request.app.state
    deps = {"qdrant": "ok", "neo4j": "ok", "postgres": "ok"}

    try:
        state.qdrant_client.get_collections()
    except Exception as e:
        deps["qdrant"] = "unavailable"
        logger.warning("Health dependency unavailable: qdrant (%s)", type(e).__name__)

    try:
        state.neo4j_driver.verify_connectivity()
    except Exception as e:
        deps["neo4j"] = "unavailable"
        logger.warning("Health dependency unavailable: neo4j (%s)", type(e).__name__)

    try:
        with get_conn(request.app) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
    except Exception as e:
        deps["postgres"] = "unavailable"
        logger.warning("Health dependency unavailable: postgres (%s)", type(e).__name__)

    overall = "ok" if all(v == "ok" for v in deps.values()) else "degraded"
    if overall != "ok":
        response.status_code = 503
    return HealthResponse(status=overall, dependencies=DependencyStatus(**deps))


@app.get("/sessions/{session_id}/documents")
def list_uploaded_documents(session_id: uuid.UUID, request: Request, identity=Depends(get_identity)):
    session_id = str(session_id)
    with get_conn(request.app) as conn:
        check_owned_session(conn, session_id, identity)
        with conn.cursor() as cur:
            cur.execute("SELECT document_id, filename, chunk_count FROM uploaded_documents WHERE session_id = %s ORDER BY filename, document_id", (session_id,))
            documents = [{"document_id": str(row[0]), "filename": row[1], "chunk_count": row[2]} for row in cur.fetchall()]
    return {"documents": documents}


@app.post("/sessions", response_model=CreateSessionResponse)
def create_session_endpoint(payload: CreateSessionRequest, request: Request, identity=Depends(get_identity)):
    with get_conn(request.app) as conn:
        session_id = create_session(conn, title=payload.title, user_id=identity)
    return CreateSessionResponse(session_id=session_id)


@app.get("/media/who/{filename}")
def source_image(filename: str, request: Request, identity=Depends(get_identity)):
    """Authenticated curated PNG access; no private files or arbitrary paths."""
    catalog = get_visual_catalog(PROJECT_ROOT / "data")
    path = catalog.image_path(filename)
    if path is None:
        raise HTTPException(status_code=404, detail="Source image not found")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.get("/sessions/{session_id}", response_model=SessionHistoryResponse)
def get_session_endpoint(session_id: uuid.UUID, request: Request, identity=Depends(get_identity)):
    session_id = str(session_id)
    with get_conn(request.app) as conn:
        check_owned_session(conn, session_id, identity)
        messages = get_session_history(conn, session_id)

    catalog = get_visual_catalog(PROJECT_ROOT / "data")
    messages = [{**message, "citations": revalidate_saved_visuals(message["citations"], catalog)}
                if message.get("citations") else message for message in messages]

    return SessionHistoryResponse(
        session_id=session_id,
        messages=[MessageOut(**m) for m in messages],
    )


@app.post("/sessions/{session_id}/documents", response_model=UploadDocumentResponse)
async def upload_document_endpoint(session_id: uuid.UUID, request: Request, file: UploadFile = File(...), identity=Depends(get_identity)):
    """Uploads are scoped to session_id directly - the session a
    document is uploaded in is the only session that can retrieve it.
    No separate user_id concept; see module docstring."""
    session_id = str(session_id)
    def check_session():
        with get_conn(request.app) as conn:
            check_owned_session(conn, session_id, identity)
    await run_in_threadpool(check_session)

    if file.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    file_bytes = await file.read(user_upload.MAX_FILE_SIZE_BYTES + 1)

    try:
        validate_upload_size(file_bytes)
    except UploadTooLargeError as e:
        raise HTTPException(status_code=413, detail=str(e))

    filename = file.filename or "Uploaded document.pdf"
    def index_upload():
        with get_conn(request.app) as conn, session_operation(conn, session_id):
            check_owned_session(conn, session_id, identity)
            return user_upload.index_document(conn, session_id, file_bytes, filename,
                                              request.app.state.qdrant_client,
                                              request.app.state.openai_client)
    try:
        result = await run_in_threadpool(index_upload)
    except UploadExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return UploadDocumentResponse(**result)


@app.get("/sessions", response_model=SessionListResponse)
def list_sessions_endpoint(request: Request, identity=Depends(get_identity)):
    with get_conn(request.app) as conn:
        sessions = list_sessions(conn) if identity is None else list_sessions(conn, user_id=identity)
    return SessionListResponse(sessions=sessions)


@app.post("/chat", response_model=ChatResponse, responses={200: {"content": {"text/event-stream": {}}}})
def chat_endpoint(payload: ChatRequest, request: Request, identity=Depends(get_identity)):
    """The main endpoint: runs the full history-aware pipeline (query
    reformulation -> hybrid retrieval + reranking -> knowledge graph
    enrichment -> grounded, cited, language-matching generation), then
    resolves and persists citations for the answer just generated.

    Citations can only be built after generate_answer_with_memory()
    returns (they need the retrieved results, which only exist inside
    that call) - see chat_memory.py's update_message_citations() for
    why this is a separate post-generation step rather than passed in
    upfront.

    Checks out ONE connection from the pool and holds it for this
    request's full duration (including generation) -
    generate_answer_with_memory() internally does several sequential
    queries against the same conn (reformulation history lookup,
    message inserts, etc.) that all need to see a single consistent
    connection, not one newly checked-out connection per internal
    call."""
    if "text/event-stream" in request.headers.get("accept", ""):
        # Reject unauthorized/missing sessions before sending HTTP 200 headers.
        with get_conn(request.app) as conn:
            check_owned_session(conn, payload.session_id, identity)
        return chat_stream_response(
            request, lambda emit: run_chat(payload, request, identity, on_event=emit), stream_error_message)
    return run_chat(payload, request, identity)


def stream_error_message(exc):
    logger.warning("Chat stream failed: type=%s", type(exc).__name__)
    if isinstance(exc, AnswerLanguageError):
        return str(exc)
    if isinstance(exc, HTTPException) and isinstance(exc.detail, str):
        return exc.detail
    if isinstance(exc, openai.APITimeoutError):
        return "The answer service timed out. Please try again."
    return "The answer could not be completed. Check chat history before retrying."


def run_chat(payload, request, identity, *, on_event=None):
    """One atomic chat pipeline shared by JSON and streaming transports."""
    state = request.app.state
    started = perf_counter()

    with get_conn(request.app) as conn, session_operation(conn, payload.session_id), transaction(conn):
        check_owned_session(conn, payload.session_id, identity)
        title_session_from_first_query(conn, payload.session_id, payload.message)

        # Blocking (two sequential OpenAI calls + cross-encoder rerank +
        # Postgres/Neo4j/Qdrant I/O) - offloaded to a worker thread so it
        # doesn't freeze the event loop for other requests (this is what
        # was causing concurrent /health and /sessions calls to hang).
        answer, results, assistant_message_id = generate_answer_with_memory(
            payload.message,
            payload.session_id,
            conn,
            qdrant_client=state.qdrant_client,
            openai_client=state.openai_client,
            neo4j_driver=state.neo4j_driver,
            user_id=payload.session_id,  # session_id IS the isolation key now
            **({"on_event": on_event} if on_event is not None else {}),
        )

        citations = build_citations(answer, results, state.who_source_urls)
        citations = attach_source_visuals(citations, results, get_visual_catalog(PROJECT_ROOT / "data"))
        update_message_citations(conn, assistant_message_id, citations)
        if on_event is not None:
            # A disconnected stream must abort before the transaction commits.
            on_event({"type": "status", "message": "Finishing your answer…"})

    logger.info("Chat request completed in %.3f seconds", perf_counter() - started)
    return ChatResponse(answer=answer, citations=citations)
