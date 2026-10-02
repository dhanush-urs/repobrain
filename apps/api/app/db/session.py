from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings

settings = get_settings()

# Determine if we're using SQLite (which requires special pool settings)
is_sqlite = settings.DATABASE_URL.startswith("sqlite")

if settings.DATABASE_URL.startswith("sqlite"):
    # SQLite doesn't support pool_size, max_overflow, pool_recycle
    # Use StaticPool for in-memory SQLite or NullPool for file-based
    if ":memory:" in settings.DATABASE_URL:
        poolclass = StaticPool
    else:
        from sqlalchemy.pool import NullPool
        poolclass = NullPool
    
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args={"check_same_thread": False},
        poolclass=poolclass,
        echo=False,
    )
else:
    engine = create_engine(
        settings.DATABASE_URL,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        pool_recycle=3600,
        echo=False,
    )

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

# Used by Celery workers only.  expire_on_commit=False prevents ORM
# identity-map staleness across the N sequential db.commit() calls issued
# by ingest_file_inventory's batch-insert loop.  Without this flag, every
# commit expires the `repository` object's attributes; the next attribute
# access triggers a lazy-reload that overwrites the in-flight "ready" write
# with whatever intermediate status was last flushed to the DB.
WorkerSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine,
)