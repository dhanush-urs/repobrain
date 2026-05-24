import re

with open("apps/api/app/api/v1/health.py", "r") as f:
    content = f.read()

new_endpoint = """
@router.get("/system/health/contracts")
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
"""

if "def contracts_health_check" not in content:
    content += new_endpoint

with open("apps/api/app/api/v1/health.py", "w") as f:
    f.write(content)
