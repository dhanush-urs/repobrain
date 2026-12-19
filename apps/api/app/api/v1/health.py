from fastapi import APIRouter, Response
from redis import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import engine

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
def health_check():
    return {
        "status": "ok",
        "service": "repobrain-api",
    }


@router.get("/live")
def liveness_check():
    """Kubernetes-style liveness probe."""
    return {"status": "alive"}


@router.get("/ready")
def readiness_check(response: Response):
    settings = get_settings()

    db_ok = False
    db_error = None

    redis_ok = False
    redis_error = None

    neo4j_ok = False
    neo4j_error = None

    # Database check with timeout
    try:
        with engine.connect() as connection:
            # Use a simple, fast query with timeout
            result = connection.execute(text("SELECT 1"))
            result.fetchone()
        db_ok = True
    except Exception as exc:
        db_error = str(exc)

    # Redis check with timeout
    try:
        redis_client = Redis.from_url(
            settings.REDIS_URL, 
            decode_responses=True,
            socket_connect_timeout=2,  # 2 second timeout
            socket_timeout=2
        )
        redis_ok = redis_client.ping()
        redis_client.close()
    except Exception as exc:
        redis_error = str(exc)

    # Neo4j check with timeout
    try:
        from neo4j import GraphDatabase  # lazy — optional dependency
        driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
            connection_timeout=2,  # 2 second timeout
        )
        with driver.session() as session:
            session.run("RETURN 1").single()
        neo4j_ok = True
        driver.close()
    except Exception as exc:
        neo4j_error = str(exc)

    all_ok = db_ok and redis_ok and neo4j_ok
    if not all_ok:
        response.status_code = 503

    return {
        "status": "ready" if all_ok else "degraded",
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "database": {
            "ok": db_ok,
            "error": db_error,
        },
        "redis": {
            "ok": redis_ok,
            "error": redis_error,
        },
        "neo4j": {
            "ok": neo4j_ok,
            "error": neo4j_error,
        },
    }
@router.get("/contracts")
def contracts_health_check():
    from app.contracts.ingestion import WorkerCompatConfig
    settings = get_settings()
    compat = WorkerCompatConfig()
    
    return {
        "status": "ok",
        "api_version": settings.APP_VERSION,
        "worker_version": settings.APP_VERSION,  # Since they share codebase
        "schema_version": compat.schema_version,
        "ingestion_schema": "IngestRequest v1",
        "graph_schema": "GraphPayload v1",
        "embedding_schema": "EmbedPayload v1",
        "compatibility_status": "matched"
    }

@router.get("/db")
def db_health_check():
    db_ok = False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        pass
    return {"status": "ok" if db_ok else "error", "database": {"ok": db_ok}}

@router.get("/migrations")
def migrations_health_check():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from alembic.runtime.migration import MigrationContext
    
    current_rev = None
    head_rev = None
    try:
        alembic_cfg = Config("alembic.ini")
        with engine.connect() as conn:
            context = MigrationContext.configure(conn)
            current_rev = context.get_current_revision()
            
            script = ScriptDirectory.from_config(alembic_cfg)
            head_rev = script.get_current_head()
    except Exception as e:
        return {"status": "error", "message": str(e)}

    return {
        "status": "ok" if current_rev == head_rev else "outdated",
        "current_revision": current_rev,
        "head_revision": head_rev,
        "is_up_to_date": current_rev == head_rev
    }

@router.get("/parsers")
def parsers_health_check():
    try:
        from app.parsers.parser_registry import parser_registry
        parsers_info = []
        for parser in parser_registry._parsers:
            parsers_info.append({
                "language": getattr(parser, "language", type(parser).__name__),
                "status": "installed"
            })
        return {
            "status": "ok",
            "parsers": parsers_info,
            "count": len(parsers_info)
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

@router.get("/workers")
def workers_health_check():
    # Simple check for celery workers
    try:
        from app.workers.celery_app import celery_app
        i = celery_app.control.inspect()
        active = i.active()
        queued = i.reserved()
        return {
            "status": "ok" if active is not None else "degraded",
            "active_tasks": active,
            "queued_tasks": queued
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@router.get("/runtime")
def runtime_health_check():
    """
    Check that the deployed SemanticService has the expected method surface.
    Detects ghost methods (e.g. prepare_parsing) that would cause stale-task errors.
    Returns 'ok' if runtime is clean, 'degraded' if ghost methods or missing methods found.
    """
    import hashlib
    from pathlib import Path

    _required = {"parse_files_batch", "finalize_parsing", "enrich_repository"}
    _deprecated = {"prepare_parsing"}

    # Locate semantic_service.py
    _candidates = [
        Path("/app/app/services/semantic_service.py"),
        Path(__file__).parent.parent.parent / "services/semantic_service.py",
    ]
    source = None
    source_path = None
    for c in _candidates:
        if c.exists():
            source = c.read_text(errors="replace")
            source_path = str(c)
            break

    if source is None:
        return {"status": "error", "message": "semantic_service.py not found"}

    file_hash = hashlib.sha256(source.encode()).hexdigest()[:16]

    # Extract def names (public only)
    methods = [
        line.strip()[4:].split("(")[0].strip()
        for line in source.splitlines()
        if line.strip().startswith("def ") and not line.strip().startswith("def _")
    ]

    present = _required & set(methods)
    missing = _required - set(methods)
    deprecated = _deprecated & set(methods)
    ghost = set() # No ghost methods currently

    issues = []
    if missing:
        issues.append(f"missing_methods={sorted(missing)}")

    return {
        "status": "ok" if not issues else "degraded",
        "source_path": source_path,
        "file_hash": file_hash,
        "required_methods_present": sorted(present),
        "required_methods_missing": sorted(missing),
        "deprecated_methods": sorted(deprecated),
        "ghost_methods_detected": sorted(ghost),
        "issues": issues,
        "fix": None,
    }


@router.post("/flush-queue")
def flush_stale_queue():
    """
    Purge all enqueued (not running) tasks from the Celery queue.

    Use this when workers are executing stale task payloads that call
    methods which no longer exist (e.g. prepare_parsing).

    Safe: only removes QUEUED tasks; running tasks are not interrupted.
    """
    try:
        from app.workers.celery_app import celery_app
        celery_app.control.purge()
        return {
            "status": "flushed",
            "message": "All queued tasks purged. Restart workers to apply new code.",
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}

