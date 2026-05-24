import re

with open("apps/api/app/main.py", "r") as f:
    content = f.read()

new_lifespan = """@asynccontextmanager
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
    
    # Example guard: if we required strict version match across distributed nodes
    if settings.APP_VERSION != compat.version:
        logger.error("FATAL: Worker contract version mismatch!")
        # In a strict environment, we could raise an exception here:
        # raise RuntimeError("Contract Version Mismatch - Restarting Containers")
    
    # 2) Initialize DB with error handling and timeout
    try:
        logger.info("Attempting database initialization...")"""

content = re.sub(r'@asynccontextmanager\nasync def lifespan\(app: FastAPI\):\n    # 1\) Configure logging first\n    configure_logging\(\)\n    logger.info\("RepoBrain API starting up..."\)\n\n    # 2\) Initialize DB with error handling and timeout\n    try:\n        logger.info\("Attempting database initialization..."\)', new_lifespan, content)

with open("apps/api/app/main.py", "w") as f:
    f.write(content)
