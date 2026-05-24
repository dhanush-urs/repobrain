import re

with open("apps/api/app/api/v1/health.py", "r") as f:
    content = f.read()

new_endpoints = """@router.get("/db")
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
"""

content = content + "\n" + new_endpoints

with open("apps/api/app/api/v1/health.py", "w") as f:
    f.write(content)

print("health.py patched")
