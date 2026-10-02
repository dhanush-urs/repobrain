"""
Repository Brain API — Deterministic Evidence-Backed Repository Understanding

Provides REST API for accessing the deterministic Repository Brain.
The graph constructs the brain; the LLM only explains verified flows.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.repository_brain import (
    BuildBrainRequest,
    BuildBrainResponse,
    RepositoryBrain,
    RepositoryBrainSummary,
)
from app.services.repository_brain_service import RepositoryBrainService
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/repos", tags=["repository-brain"])


def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository {repo_id} not found"
        )
    return repo


@router.post(
    "/{repo_id}/brain",
    response_model=BuildBrainResponse,
    status_code=status.HTTP_200_OK,
    summary="Build Repository Brain",
    description="""
Build or rebuild the complete deterministic Repository Brain for a repository.

The Repository Brain is a structured, evidence-backed representation of the repository
that combines:
- Technology stack (languages, frameworks, databases, infrastructure)
- API endpoints with handlers and HANDLES relationships
- Architecture patterns with evidence
- Business domains and modules
- Symbol graph with CALLS, REFERENCES, IMPORTS, INHERITS, IMPLEMENTS edges
- Execution flows from entry points via CALLS/HANDLES chains
- Impact analysis categories (execution, API, test, reference, inheritance, implementation, module)
- Database evidence (types, ORMs, tables, models, migrations)
- Dependencies (declared, imported, execution)
- Configuration (env vars, Docker, k8s, ports)
- README claims with implementation evidence comparison

The LLM does NOT construct this graph — the graph is built deterministically
from the verified Symbol Graph and existing intelligence services.
""",
)
def build_brain(
    repo_id: str,
    request: BuildBrainRequest,
    db: Session = Depends(get_db),
) -> BuildBrainResponse:
    """
    Build or rebuild the complete Repository Brain.
    
    Args:
        repo_id: Repository ID
        request: BuildBrainRequest with options (max_depth, include_inferred, etc.)
        db: Database session
        
    Returns:
        BuildBrainResponse with the complete RepositoryBrain
        
    Raises:
        HTTPException: If repository not found or not ready
    """
    logger.info(f"Building Repository Brain for repo {repo_id}")
    
    repo = _get_repo_or_404(repo_id, db)
    
    # Check if repository is ready for brain building
    if repo.status not in ("ready", "embedded"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository is not ready for brain building. Current status: {repo.status}"
        )
    
    try:
        service = RepositoryBrainService(db)
        result = service.build_brain(BuildBrainRequest(
            repository_id=repo_id,
            max_depth=request.max_depth,
            include_inferred=request.include_inferred,
            include_flows=request.include_flows,
            include_impact=request.include_impact,
            include_database=request.include_database,
            include_dependencies=request.include_dependencies,
            include_configuration=request.include_configuration,
            include_readme_claims=request.include_readme_claims,
        ))
        
        logger.info(
            f"Repository Brain built for {repo_id} in {result.build_time_ms}ms"
        )
        return result
        
    except ValueError as e:
        logger.error(f"Invalid request for brain building: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Brain building failed for {repo_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Brain building failed"
        )


@router.get(
    "/{repo_id}/brain",
    response_model=RepositoryBrain,
    status_code=200,
    summary="Get cached Repository Brain",
    description="""
Retrieve the cached Repository Brain for a repository.

Returns the full structured Repository Brain with all evidence.
The brain must have been previously built via POST /{repo_id}/brain.
""",
)
def get_brain(
    repo_id: str,
    db: Session = Depends(get_db),
) -> RepositoryBrain:
    """
    Retrieve the cached Repository Brain.
    
    Returns the full structured RepositoryBrain with all evidence sections.
    The brain must have been previously built via POST /{repo_id}/brain.
    
    Raises:
        HTTPException: 404 if repository not found or brain not built
    """
    repo = _get_repo_or_404(repo_id, db)
    
    # Check if brain exists
    from app.db.models.embedding_chunk import EmbeddingChunk
    count = db.scalar(
        select(func.count(EmbeddingChunk.id)).where(
            EmbeddingChunk.repository_id == repo_id,
            EmbeddingChunk.chunk_type == "brain_summary",
        )
    ) or 0
    
    if count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository Brain not built yet. POST to /{repo_id}/brain first."
        )
    
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(
        repository_id=repo_id,
        max_depth=10,
        include_inferred=False,
    )
    result = service.build_brain(request)
    
    return result.brain


@router.get(
    "/{repo_id}/brain/summary",
    response_model=RepositoryBrainSummary,
    status_code=200,
    summary="Get Repository Brain Summary",
    description="""
Get a summary of the Repository Brain without full evidence detail.

Returns a condensed view with key metrics and evidence counts.
""",
)
def get_brain_summary(
    repo_id: str,
    db: Session = Depends(get_db),
) -> RepositoryBrainSummary:
    """Get a summary of the Repository Brain."""
    repo = _get_repo_or_404(repo_id, db)
    
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(
        repository_id=repo_id,
        max_depth=10,
        include_inferred=False,
    )
    result = service.build_brain(request)
    
    return RepositoryBrainSummary(
        identity=result.brain.identity,
        system_type=result.brain.system_type,
        technology=result.brain.technology,
        apis=result.brain.apis,
        architecture=result.brain.architecture,
        database=result.brain.database,
        domains=result.brain.domains,
        evidence_map=result.brain.evidence_map,
        provenance_notes=result.brain.provenance_notes,
    )


# Technology endpoint
@router.get(
    "/{repo_id}/brain/technology",
    status_code=200,
    summary="Get Technology Evidence",
    description="Get technology stack evidence: languages, frameworks, databases, infrastructure, AI/ML, queues, ORMs.",
)
def get_technology_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get technology stack evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "technology": result.brain.technology}


# API endpoint
@router.get(
    "/{repo_id}/brain/apis",
    status_code=200,
    summary="Get API Evidence",
    description="Get API endpoints with handlers, HANDLES edges, frameworks, and evidence.",
)
def get_api_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get API endpoints with handler evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "apis": result.brain.apis}


# Architecture endpoint
@router.get(
    "/{repo_id}/brain/architecture",
    status_code=200,
    summary="Get Architecture Evidence",
    description="Get architecture pattern, confidence, evidence, and structural evidence.",
)
def get_architecture_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get architecture pattern evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "architecture": result.brain.architecture}


# Domains endpoint
@router.get(
    "/{repo_id}/brain/domains",
    status_code=200,
    summary="Get Domain Evidence",
    description="Get business domains with files, symbols, and confidence scores.",
)
def get_domain_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get business domain evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "domains": result.brain.domains}


# Symbols endpoint
@router.get(
    "/{repo_id}/brain/symbols",
    status_code=200,
    summary="Get Symbol Graph Evidence",
    description="Get symbol graph metrics: total symbols, CALLS/REFERENCES/IMPORTS/INHERITS/IMPLEMENTS edges with provenance.",
)
def get_symbol_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get symbol graph evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "symbols": result.brain.symbols}


# Flow endpoint
@router.get(
    "/{repo_id}/brain/flows",
    status_code=200,
    summary="Get Flow Evidence",
    description="Get execution flows from entry points via CALLS/HANDLES chains with boundaries.",
)
def get_flow_evidence(
    repo_id: str,
    max_depth: int = 10,
    include_inferred: bool = False,
    db: Session = Depends(get_db),
):
    """Get execution flow evidence from entry points."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(
        repository_id=repo_id,
        max_depth=max_depth,
        include_inferred=True,
        include_flows=True,
    )
    result = service.build_brain(request)
    return {"repository_id": repo_id, "flows": result.brain.flows}


# Impact endpoint
@router.get(
    "/{repo_id}/brain/impact",
    status_code=200,
    summary="Get Impact Evidence",
    description="Get impact analysis: execution, API, test, reference, inheritance, implementation, module impact with blast radius.",
)
def get_impact_evidence(
    repo_id: str,
    max_depth: int = 10,
    include_inferred: bool = False,
    db: Session = Depends(get_db),
):
    """Get impact analysis evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(
        repository_id=repo_id,
        max_depth=max_depth,
        include_inferred=include_inferred,
        include_impact=True,
    )
    result = service.build_brain(request)
    return {"repository_id": repo_id, "impact": result.brain.impact}


# Database endpoint
@router.get(
    "/{repo_id}/brain/database",
    status_code=200,
    summary="Get Database Evidence",
    description="Get database evidence: types, ORMs, tables, models, migrations, connection config.",
)
def get_database_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get database layer evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False, include_database=True)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "database": result.brain.database}


# Dependencies endpoint
@router.get(
    "/{repo_id}/brain/dependencies",
    status_code=200,
    summary="Get Dependency Evidence",
    description="Get dependency evidence: declared, imported, and execution dependencies with provenance.",
)
def get_dependency_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get dependency evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False, include_dependencies=True)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "dependencies": result.brain.dependencies}


# Configuration endpoint
@router.get(
    "/{repo_id}/brain/configuration",
    status_code=200,
    summary="Get Configuration Evidence",
    description="Get configuration evidence: env vars, config files, Docker, k8s, ports, service URLs.",
)
def get_configuration_evidence(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get configuration evidence."""
    _get_repo_or_404(repo_id, db)
    service = RepositoryBrainService(db)
    request = BuildBrainRequest(repository_id=repo_id, max_depth=10, include_inferred=False, include_configuration=True)
    result = service.build_brain(request)
    return {"repository_id": repo_id, "configuration": result.brain.configuration}


# Brain stats endpoint
@router.get(
    "/{repo_id}/brain/stats",
    status_code=200,
    summary="Get Repository Brain Statistics",
    description="Get brain statistics: symbol counts, edge counts, API counts, CALLS edge status breakdown.",
)
def get_brain_stats(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """Get brain statistics for a repository."""
    _get_repo_or_404(repo_id, db)
    
    from app.db.models.symbol import Symbol
    from app.db.models.symbol_edge import SymbolEdge
    from app.services.impact_reverse_index import impact_reverse_index_factory
    
    reverse_index = impact_reverse_index_factory.get_index(db, repo_id)
    stats = reverse_index.stats()
    
    # Count edge types
    edge_counts = db.query(
        SymbolEdge.edge_type,
        func.count(SymbolEdge.id)
    ).filter(
        SymbolEdge.repository_id == repo_id,
        SymbolEdge.verified == True
    ).group_by(SymbolEdge.edge_type).all()
    
    edge_type_counts = {etype: count for etype, count in edge_counts}
    
    return {
        "repository_id": repo_id,
        "symbols": stats.get("total_symbols", 0),
        "symbols_with_callees": stats.get("symbols_with_callees", 0),
        "symbols_with_callers": stats.get("symbols_with_callers", 0),
        "total_edges": stats.get("total_edges", 0),
        "edge_types": edge_type_counts,
        "calls_edges": edge_type_counts.get("CALLS", 0),
        "handles_edges": edge_type_counts.get("HANDLES", 0),
    }


from sqlalchemy import func