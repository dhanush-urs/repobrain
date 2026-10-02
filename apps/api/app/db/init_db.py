import logging
import os

from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.runtime.migration import MigrationContext
from app.db.base import Base
from app.db.session import engine

logger = logging.getLogger(__name__)

# Columns that must exist in the files table but are not created by the initial
# create_all() because they were added in a later migration.  We apply them
# idempotently (IF NOT EXISTS) so this is safe to run on every startup.
_FILES_EXTRA_COLUMNS: list[tuple[str, str]] = [
    ("importance_score", "FLOAT"),
    ("summary_text",     "TEXT"),
    ("responsibilities", "TEXT"),
    ("imports_list",     "TEXT"),
    ("exports_list",     "TEXT"),
    ("framework_hints",  "TEXT"),
]


def _ensure_extra_columns(conn) -> None:
    """Add any missing optional columns to the files table (idempotent)."""
    # Check existing columns first to avoid Postgres transaction aborts on error
    res = conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='files'"))
    existing_cols = {row[0] for row in res}
    
    for col_name, col_type in _FILES_EXTRA_COLUMNS:
        if col_name not in existing_cols:
            try:
                # Use savepoint to prevent transaction abort if something else goes wrong
                with conn.begin_nested():
                    conn.execute(
                        text(f"ALTER TABLE files ADD COLUMN {col_name} {col_type}")
                    )
            except Exception as exc:
                logger.warning(f"Could not add column files.{col_name}: {exc}")


def init_db() -> None:
    """Initialize database with schema validation and self-healing migrations."""
    app_env = os.getenv("APP_ENV", "development").lower()

    # In test mode, skip ALL schema operations - conftest handles schema creation via create_all()
    if app_env == "test":
        logger.info("Test mode: skipping ALL schema operations, conftest handles schema")
        return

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
        logger.info(f"Dev mode (APP_ENV={app_env}): running create_all() for local convenience.")
        Base.metadata.create_all(bind=engine)

    # 3. Ensure enrichment columns added by migration a0a725601d8a are present.
    with engine.begin() as conn:
        _ensure_extra_columns(conn)
    logger.info("init_db: extra column check complete.")