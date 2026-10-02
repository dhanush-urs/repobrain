"""
Impact Analysis API Endpoint

Provides REST API for repository impact analysis.
"""
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.impact import (
    ImpactAnalysisRequest,
    ImpactAnalysisResponse,
    ImpactTarget,
)
from app.services.impact_analyzer import analyze_impact as run_impact_analysis

logger = logging.getLogger(__name__)

router = APIRouter(tags=["impact"])


@router.post(
    "/repos/{repo_id}/impact/symbol",
    response_model=ImpactAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze repository symbol impact",
    description="""
Analyze the impact of changing a specific symbol, file, or API endpoint in a repository.

Uses the verified Symbol Graph to compute:
- **execution_impact**: Direct and transitive callers via CALLS edges
- **api_impact**: API endpoints affected via HANDLES -> CALLS chains
- **test_impact**: Test symbols that call/reference the target
- **reference_impact**: Type annotations, variable references, constants
- **inheritance_impact**: Subclasses of a class/interface
- **implementation_impact**: Implementations of an interface
- **module_impact**: Files that import the target module

Each impact includes:
- Entity identifier and type
- Distance from target
- Full path with line-level evidence
- Relationship type and verification status
""",
)
def analyze_impact(
    repo_id: str,
    request: ImpactAnalysisRequest,
    db: Session = Depends(get_db),
) -> ImpactAnalysisResponse:
    """
    Analyze impact for a repository target.
    
    Args:
        repo_id: Repository ID
        request: Impact analysis request with target, max_depth, include_inferred
        db: Database session
        
    Returns:
        ImpactAnalysisResponse with categorized impacts and blast radius
        
    Raises:
        HTTPException: If repository not found or target invalid
    """
    logger.info(f"Impact analysis requested for repo {repo_id}, target: {request.target.identifier}")
    
    # Verify repository exists
    from app.db.models.repository import Repository
    repository = db.get(Repository, repo_id)
    if not repository:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found"
        )
    
    try:
        # Run impact analysis
        result = run_impact_analysis(
            db=db,
            repository_id=repo_id,
            target=request.target,
            max_depth=request.max_depth,
            include_inferred=request.include_inferred,
        )
        
        # Build response
        response = ImpactAnalysisResponse(**result)
        
        logger.info(
            f"Impact analysis completed for {request.target.identifier} in repo {repo_id}: "
            f"execution={len(response.execution_impact)}, "
            f"api={len(response.api_impact)}, "
            f"test={len(response.test_impact)}, "
            f"blast_radius.direct={response.blast_radius.direct_symbols}"
        )
        
        return response
        
    except ValueError as e:
        logger.error(f"Invalid target for impact analysis: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Impact analysis failed for {request.target.identifier} in repo {repo_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Impact analysis failed"
        )


@router.get(
    "/repos/{repo_id}/impact/symbols",
    status_code=status.HTTP_200_OK,
    summary="List available symbols for impact analysis",
    description="Returns all symbols in the repository that can be used as impact targets.",
)
def list_impact_symbols(
    repo_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """List all symbols available for impact analysis in a repository."""
    from app.db.models.repository import Repository
    from app.db.models.symbol import Symbol
    from sqlalchemy import select
    
    repository = db.get(Repository, repo_id)
    if not repository:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found"
        )
    
    symbols = db.scalars(
        select(Symbol).where(Symbol.repository_id == repo_id)
    ).all()
    
    return {
        "repository_id": repo_id,
        "symbols": [
            {
                "id": s.id,
                "name": s.name,
                "qualified_name": s.qualified_name,
                "type": s.symbol_type,
                "file": s.file_id,
                "line": s.start_line,
            }
            for s in symbols
        ],
        "count": len(symbols),
    }


@router.get(
    "/repos/{repo_id}/impact/stats",
    status_code=status.HTTP_200_OK,
    summary="Get impact analysis statistics for repository",
    description="Returns statistics about the reverse index for this repository.",
)
def get_impact_stats(
    repo_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Get impact analysis statistics for a repository."""
    from app.db.models.repository import Repository
    from app.services.impact_reverse_index import impact_reverse_index_factory
    
    repository = db.get(Repository, repo_id)
    if not repository:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found"
        )
    
    reverse_index = impact_reverse_index_factory.get_index(db, repo_id)
    stats = reverse_index.stats()
    
    return {
        "repository_id": repo_id,
        **stats,
    }