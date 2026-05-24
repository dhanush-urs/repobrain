import re

with open("apps/api/app/db/init_db.py", "r") as f:
    content = f.read()

# We need to add a schema validation check.
# Let's import alembic config and script directories
import_marker = "from sqlalchemy import text"
import_replacement = """from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.runtime.migration import MigrationContext"""
content = content.replace(import_marker, import_replacement)

# We want to replace the current init_db logic.

new_init_db = """def init_db() -> None:
    \"\"\"Initialize database with schema validation and self-healing migrations.\"\"\"
    app_env = os.getenv("APP_ENV", "development").lower()

    # 1. Check schema drift using Alembic
    logger.info("Validating database schema migrations...")
    alembic_cfg = Config("alembic.ini")
    
    with engine.begin() as conn:
        context = MigrationContext.configure(conn)
        current_rev = context.get_current_revision()
        
        script = ScriptDirectory.from_config(alembic_cfg)
        head_rev = script.get_current_head()

    logger.info(f"DB Current Revision: {current_rev}")
    logger.info(f"Alembic Head Revision: {head_rev}")

    if current_rev != head_rev:
        logger.warning(f"Schema mismatch detected: DB is at {current_rev}, but head is {head_rev}")
        if app_env == "production":
            logger.error("Production mode: Refusing to auto-migrate. Please run `alembic upgrade head`.")
            raise RuntimeError(f"Database schema mismatch. Please run migrations. Current: {current_rev}, Expected: {head_rev}")
        else:
            logger.info(f"Dev/test mode: Auto-applying migrations to self-heal schema...")
            import alembic.command
            alembic.command.upgrade(alembic_cfg, "head")
            logger.info("Migrations applied successfully.")
    else:
        logger.info("Database schema is up to date.")

    # 2. In dev mode, still run create_all just in case it's a completely fresh DB
    if app_env != "production":
        logger.info(f"Dev/test mode (APP_ENV={app_env}): running create_all() for local convenience.")
        Base.metadata.create_all(bind=engine)

    # 3. Ensure enrichment columns added by migration a0a725601d8a are present.
    with engine.begin() as conn:
        _ensure_extra_columns(conn)
    logger.info("init_db: extra column check complete.")"""

# Replace the old init_db block
search_regex = r"def init_db\(\) -> None:.*"
content = re.sub(search_regex, new_init_db, content, flags=re.DOTALL)

with open("apps/api/app/db/init_db.py", "w") as f:
    f.write(content)

print("init_db.py patched")
