"""Guided Demo endpoints — structured repository walkthrough generation."""
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.guided_demo_service import GuidedDemoService
from app.services.repository_service import RepositoryService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["guided_demo"])


@router.get("/repos/{repo_id}/guided-demo")
def get_guided_demo(repo_id: str, db: Session = Depends(get_db)):
    """Return the latest cached guided demo result, or 404 if not yet generated."""
    repo_svc = RepositoryService(db)
    repo = repo_svc.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    svc = GuidedDemoService(db)
    result = svc.get_latest(repo_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Guided demo not yet generated. POST to /guided-demo/generate first.")
    return result


@router.post("/repos/{repo_id}/guided-demo/generate")
def generate_guided_demo(repo_id: str, db: Session = Depends(get_db)):
    """Generate (or regenerate) the guided demo for a repository."""
    repo_svc = RepositoryService(db)
    repo = repo_svc.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    if repo.status not in ("ready", "indexed", "parsed", "embedding", "embedded", "connected"):
        raise HTTPException(
            status_code=422,
            detail=f"Repository is not ready for analysis (status={repo.status}). Index it first.",
        )

    try:
        svc = GuidedDemoService(db)
        result = svc.generate(repo)
        return result
    except Exception:
        logger.exception("Guided demo generation failed for repo %s", repo_id)
        raise HTTPException(status_code=500, detail="Guided demo generation failed. Please try again.")
