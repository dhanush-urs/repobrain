"""
Flow Tracing API — Deterministic Forward CALLS Traversal

Provides API endpoints for tracing execution flow from entry points
through the verified Symbol Graph using CALLS relationships.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.flow import (
    FlowTarget,
    FlowTargetType,
    FlowTraceRequest,
    FlowTraceResponse,
)
from app.services.flow_tracer import trace_flow
from app.services.repository_service import RepositoryService

router = APIRouter(prefix="/repos", tags=["flow"])


@router.post("/{repo_id}/flow/symbol", response_model=FlowTraceResponse)
def trace_symbol_flow(
    repo_id: str,
    request: FlowTraceRequest,
    db: Session = Depends(get_db),
):
    """
    Trace execution flow from a symbol entry point.
    
    Performs deterministic forward CALLS traversal from the entry symbol
    through the verified Symbol Graph.
    
    Args:
        repo_id: Repository ID
        request: FlowTraceRequest with symbol identifier, max_depth, include_inferred
        
    Returns:
        FlowTraceResponse with paths, boundaries, and evidence
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Validate target type
    if request.target.type != FlowTargetType.SYMBOL:
        raise HTTPException(
            status_code=400,
            detail="This endpoint expects target.type = 'symbol'"
        )

    return trace_flow(
        db=db,
        repository_id=repo_id,
        target=request.target,
        max_depth=request.max_depth,
        include_inferred=request.include_inferred,
    )


@router.post("/{repo_id}/flow/api", response_model=FlowTraceResponse)
def trace_api_flow(
    repo_id: str,
    request: FlowTraceRequest,
    db: Session = Depends(get_db),
):
    """
    Trace execution flow from an API endpoint.
    
    Traverses: API Endpoint --HANDLES--> Handler --CALLS--> Downstream functions
    
    Args:
        repo_id: Repository ID
        request: FlowTraceRequest with target.type='api_endpoint' and 
                 identifier='METHOD /path' (e.g., 'POST /login')
        
    Returns:
        FlowTraceResponse with paths, boundaries, and evidence
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    # Validate target type
    if request.target.type != FlowTargetType.API_ENDPOINT:
        raise HTTPException(
            status_code=400,
            detail="This endpoint expects target.type = 'api_endpoint'"
        )

    return trace_flow(
        db=db,
        repository_id=repo_id,
        target=request.target,
        max_depth=request.max_depth,
        include_inferred=request.include_inferred,
    )


@router.get("/{repo_id}/flow/symbols")
def list_flow_symbols(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    List all symbols in the repository that can be used as flow entry points.
    
    Returns symbols with qualified names, types, and file locations.
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.db.models.symbol import Symbol
    symbols = db.query(Symbol).filter(Symbol.repository_id == repo_id).all()

    return {
        "repository_id": repo_id,
        "symbols": [
            {
                "id": s.id,
                "name": s.name,
                "qualified_name": s.qualified_name,
                "symbol_type": s.symbol_type,
                "file_id": s.file_id,
                "start_line": s.start_line,
                "end_line": s.end_line,
            }
            for s in symbols
        ],
        "total": len(symbols),
    }


@router.get("/{repo_id}/flow/stats")
def get_flow_stats(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Get flow tracing statistics for a repository.
    
    Returns counts of symbols, CALLS edges, HANDLES edges, and graph health.
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.db.models.symbol import Symbol
    from app.db.models.symbol_edge import SymbolEdge
    from app.services.impact_reverse_index import impact_reverse_index_factory

    # Get reverse index stats
    reverse_index = impact_reverse_index_factory.get_index(db, repo_id)
    index_stats = reverse_index.stats()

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
        "symbols": index_stats.get("total_symbols", 0),
        "symbols_with_callees": index_stats.get("symbols_with_callees", 0),
        "symbols_with_callers": index_stats.get("symbols_with_callers", 0),
        "total_edges": index_stats.get("total_edges", 0),
        "edge_types": edge_type_counts,
        "calls_edges": edge_type_counts.get("CALLS", 0),
        "handles_edges": edge_type_counts.get("HANDLES", 0),
    }