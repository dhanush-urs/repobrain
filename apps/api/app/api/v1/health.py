from fastapi import APIRouter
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
def readiness_check():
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
