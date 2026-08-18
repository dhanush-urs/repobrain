from typing import Generator

from sqlalchemy.orm import Session

from app.db.session import SessionLocal


def get_db() -> Generator[Session | None, None, None]:
    """
    Database session dependency with proper error handling and cleanup.
    
    Yields a database session for request handlers and ensures cleanup.
    In degraded mode (DB unavailable), yields None to allow graceful degradation.
    """
    db = None
    try:
        db = SessionLocal()
    except Exception as e:
        # Degraded mode: allow API routes to continue without DB
        # Log the error for monitoring
        import logging
        logger = logging.getLogger(__name__)
        logger.error(f"Database connection failed: {e}")
        yield None
        return
        
    try:
        yield db
    finally:
        if db:
            db.close()