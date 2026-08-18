import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.rate_limit import rate_limit_middleware
from app.db.init_db import init_db

logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1) Configure logging first
    configure_logging()
    logger.info("RepoBrain API starting up...")

    # 1.5) Validate Contracts & Revisions
    from app.contracts.ingestion import WorkerCompatConfig
    import os
    compat = WorkerCompatConfig()
    git_rev = os.environ.get("GIT_COMMIT", "dev")
    logger.info(f"SERVICE STARTUP: API Version {settings.APP_VERSION}")
    logger.info(f"SERVICE STARTUP: Schema Version {compat.schema_version}")
    logger.info(f"SERVICE STARTUP: Git Revision {git_rev}")
    
    # 1.6) Runtime method validation — detect ghost methods before serving requests
    try:
        from pathlib import Path as _Path
        _ss_candidates = [
            _Path("/app/app/services/semantic_service.py"),
            _Path(__file__).parent / "services/semantic_service.py",
        ]
        _ss_src = None
        for _c in _ss_candidates:
            if _c.exists():
                _ss_src = _c.read_text(errors="replace")
                break
        if _ss_src:
            _deprecated = ["prepare_parsing"]
            _ghost = [] # No ghost methods currently
            
            _found_ghosts = [m for m in _ghost if m in _ss_src]
            _found_deprecated = [m for m in _deprecated if m in _ss_src]
            
            if _found_ghosts:
                logger.error(
                    "STARTUP RUNTIME MISMATCH: ghost methods found in SemanticService: %s. "
                    "This indicates STALE CODE in the container. "
                    "Rebuild the image or call POST /api/v1/health/flush-queue to clear stale tasks.",
                    _found_ghosts,
                )
            else:
                logger.info("STARTUP RUNTIME OK: SemanticService has no ghost methods")
                if _found_deprecated:
                    logger.info("STARTUP RUNTIME OK: SemanticService has deprecated compatibility methods: %s", _found_deprecated)
    except Exception as _rv_err:
        logger.warning("STARTUP: runtime validation failed (non-fatal): %s", _rv_err)

    # 1.7) LLM Provider Validation
    try:
        from app.llm.providers import get_chat_provider, check_ollama_health
        from app.core.config import get_settings
        
        provider = get_chat_provider()
        _s = get_settings()
        
        if provider:
            logger.info(f"STARTUP LLM: Selected Provider: {provider.__class__.__name__}, Model: {provider.model_name}")
            if _s.LLM_PROVIDER == "ollama":
                health = check_ollama_health(_s.OLLAMA_BASE_URL)
                if health.get("status") == "healthy":
                    logger.info(f"STARTUP LLM: Ollama is healthy. Available models: {len(health.get('models', []))}")
                    # Check if the requested model is actually pulled
                    if not any(m.get("name", "").startswith(_s.OLLAMA_MODEL) for m in health.get("models", [])):
                        logger.warning(f"STARTUP LLM: Model '{_s.OLLAMA_MODEL}' not found in Ollama! Retrieval may fail.")
                else:
                    logger.error(f"STARTUP LLM: Ollama health check failed: {health.get('error')}")
        else:
            logger.error("STARTUP LLM: No LLM Provider configured or available!")
    except Exception as llm_err:
        logger.error(f"STARTUP LLM: Validation crashed: {llm_err}")

    # Version guard (informational — relaxed in dev, strict in prod)
    if settings.APP_VERSION != compat.version:
        logger.warning(
            "STARTUP: Worker contract version mismatch (api=%s contract=%s). "
            "This may cause task failures if the worker code does not match.",
            settings.APP_VERSION, compat.version,
        )

    # 2) Initialize DB with error handling and timeout
    try:
        logger.info("Attempting database initialization...")
        init_db()
        logger.info("Database initialization completed successfully")
    except Exception as exc:
        logger.warning(f"Database initialization failed on startup: {exc}")
        logger.warning("Service is starting in DEGRADED mode (DB unavailable)")
        # Continue startup - don't block on DB issues

    # 3) Runtime state sanity validation — emit warnings for dirty state, never block
    try:
        from app.db.session import SessionLocal
        from sqlalchemy import text as _text

        with SessionLocal() as _db:
            # 3a) Zombie repos: status=ready but no files in DB (failed ingestion left ghost)
            _zombies = _db.execute(_text(
                "SELECT id, full_name, status FROM repositories "
                "WHERE status = 'ready' AND total_files = 0"
            )).fetchall()
            if _zombies:
                logger.warning(
                    "STARTUP SANITY: %d zombie repo(s) detected (status=ready, files=0): %s. "
                    "These repos completed ingestion but persisted no files. "
                    "Re-index or run DELETE FROM repositories WHERE status='ready' AND total_files=0.",
                    len(_zombies),
                    [r[1] for r in _zombies],
                )

            # 3b) Stuck repos: status is an in-progress stage, not a terminal state
            _stuck = _db.execute(_text(
                "SELECT id, full_name, status, updated_at FROM repositories "
                "WHERE status NOT IN ('ready', 'failed', 'error', 'pending') "
                "AND updated_at < NOW() - INTERVAL '2 hours'"
            )).fetchall()
            if _stuck:
                logger.warning(
                    "STARTUP SANITY: %d repo(s) stuck in non-terminal state for >2h: %s. "
                    "Worker may have crashed mid-pipeline. Check Celery logs.",
                    len(_stuck),
                    [(r[1], r[2]) for r in _stuck],
                )

            # 3c) Orphan pipeline runs: run exists but parent repo no longer does
            _orphan_runs = _db.execute(_text(
                "SELECT COUNT(*) FROM repository_pipeline_runs rpr "
                "LEFT JOIN repositories r ON r.id = rpr.repository_id "
                "WHERE r.id IS NULL"
            )).scalar() or 0
            if _orphan_runs:
                logger.warning(
                    "STARTUP SANITY: %d orphaned pipeline run row(s) detected "
                    "(pipeline_run with no parent repository). Safe to delete.",
                    _orphan_runs,
                )

            # 3d) Count total repos for informational startup log
            _total_repos = _db.execute(_text("SELECT COUNT(*) FROM repositories")).scalar() or 0
            _ready_repos = _db.execute(_text("SELECT COUNT(*) FROM repositories WHERE status='ready'")).scalar() or 0
            logger.info(
                "STARTUP STATE: %d total repos, %d ready, %d zombies, %d stuck, %d orphan runs",
                _total_repos, _ready_repos, len(_zombies), len(_stuck), _orphan_runs,
            )

        # 3e) Stale Celery queue check via Redis
        try:
            import redis as _redis_lib
            import os as _os
            _redis_url = _os.getenv("REDIS_URL", "redis://redis:6379/0")
            _r = _redis_lib.from_url(_redis_url, socket_connect_timeout=2)
            _celery_queue_len = _r.llen("celery")
            if _celery_queue_len > 0:
                logger.warning(
                    "STARTUP SANITY: Redis 'celery' queue has %d pending task(s). "
                    "These may be stale payloads from a previous run. "
                    "To purge: docker compose exec redis redis-cli DEL celery",
                    _celery_queue_len,
                )
            else:
                logger.info("STARTUP SANITY: Redis celery queue is empty — clean state.")
        except Exception as _redis_err:
            logger.info("STARTUP SANITY: Redis queue check skipped (%s)", _redis_err)

    except Exception as _sanity_err:
        logger.warning("STARTUP: state sanity checks failed (non-fatal): %s", _sanity_err)

    logger.info("RepoBrain API startup complete - ready to serve requests")
    yield
    logger.info("RepoBrain API shutting down...")


from app.core.input_validation import input_validation_middleware

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add rate limiting middleware
app.middleware("http")(rate_limit_middleware)

# Add input validation middleware
app.middleware("http")(input_validation_middleware)


# Add request ID middleware
@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    return response


register_exception_handlers(app)
app.include_router(api_router)


@app.get("/")
def root():
    return {
        "message": "RepoBrain API is running",
        "version": settings.APP_VERSION,
        "docs": "/docs",
    }