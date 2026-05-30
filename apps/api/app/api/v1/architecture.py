"""
API endpoints for architecture scoring, circular dependencies, and health dashboard.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.architecture import (
    ArchitectureScoreResponse,
    CircularDependencyResponse,
    CycleItem,
    HealthDashboardResponse,
    HealthSummary,
    TechnicalDebtResponse,
)
from app.services.repository_service import RepositoryService
from app.services.architecture_scoring_service import ArchitectureScoringService
from app.services.circular_dependency_service import CircularDependencyDetector
from app.services.health_dashboard_service import HealthDashboardService
from app.services.technical_debt_service import TechnicalDebtDetector


router = APIRouter(tags=["architecture", "health"])


@router.get("/repos/{repo_id}/architecture-score", response_model=ArchitectureScoreResponse)
def get_architecture_score(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Get architecture quality score for a repository.
    
    Returns a 0-10 score with strengths, weaknesses, and recommendations.
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    scoring_service = ArchitectureScoringService(db)
    score_result = scoring_service.compute_architecture_score(repo_id)
    
    return ArchitectureScoreResponse(
        repository_id=repo_id,
        score=score_result.score,
        strengths=score_result.strengths,
        weaknesses=score_result.weaknesses,
        recommendations=score_result.recommendations,
        breakdown=score_result.breakdown,
    )


@router.get("/repos/{repo_id}/circular-dependencies", response_model=CircularDependencyResponse)
def get_circular_dependencies(
    repo_id: str,
    max_cycles: int = 50,
    db: Session = Depends(get_db),
):
    """
    Detect circular dependencies in a repository.
    
    Uses DFS-based cycle detection to find cycles like A → B → C → A.
    Returns cycles sorted by severity (critical, high, medium, low).
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    detector = CircularDependencyDetector(db)
    result = detector.detect_cycles(repo_id, max_cycles=max_cycles)
    
    return CircularDependencyResponse(
        repository_id=repo_id,
        total_cycles=result.total_cycles,
        cycles=[CycleItem(**cycle.to_dict()) for cycle in result.cycles],
        affected_files=list(result.affected_files),
        affected_count=len(result.affected_files),
        critical_count=result.critical_count,
        high_count=result.high_count,
        medium_count=result.medium_count,
        low_count=result.low_count,
    )


@router.get("/repos/{repo_id}/health-dashboard", response_model=HealthDashboardResponse)
def get_health_dashboard(
    repo_id: str,
    db: Session = Depends(get_db),
):
    """
    Get comprehensive health dashboard for a repository.
    
    Aggregates metrics into scores for:
    - Code Quality (0-100)
    - Architecture Health (0-100)
    - Dependency Health (0-100)
    - Documentation Coverage (0-100)
    - Overall Health (0-100)
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    dashboard_service = HealthDashboardService(db)
    metrics = dashboard_service.compute_health_dashboard(repo_id)
    
    return HealthDashboardResponse(
        repository_id=repo_id,
        scores=metrics.to_dict()["scores"],
        breakdowns=metrics.to_dict()["breakdowns"],
        summary=HealthSummary(
            total_files=metrics.total_files,
            total_lines=metrics.total_lines,
            test_ratio=metrics.test_ratio,
            avg_file_complexity=metrics.avg_file_complexity,
            risk_distribution=metrics.risk_distribution,
        ),
    )


@router.get("/repos/{repo_id}/enhanced-overview")
def get_enhanced_overview(repo_id: str, db: Session = Depends(get_db)):
    """
    Get enhanced overview combining architecture score, circular dependencies, and health dashboard.
    
    This is a convenience endpoint that returns all intelligence data in one call.
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    # Compute all metrics
    arch_service = ArchitectureScoringService(db)
    arch_score = arch_service.compute_architecture_score(repo_id)
    
    cycle_detector = CircularDependencyDetector(db)
    cycles = cycle_detector.detect_cycles(repo_id, max_cycles=20)
    
    health_service = HealthDashboardService(db)
    health = health_service.compute_health_dashboard(repo_id)
    
    return {
        "repository_id": repo_id,
        "architecture_score": {
            "repository_id": repo_id,
            "score": arch_score.score,
            "strengths": arch_score.strengths,
            "weaknesses": arch_score.weaknesses,
            "recommendations": arch_score.recommendations,
            "breakdown": arch_score.breakdown,
        },
        "circular_dependencies": {
            "repository_id": repo_id,
            "total_cycles": cycles.total_cycles,
            "cycles": [c.to_dict() for c in cycles.cycles],
            "affected_files": list(cycles.affected_files),
            "affected_count": len(cycles.affected_files),
            "critical_count": cycles.critical_count,
            "high_count": cycles.high_count,
            "medium_count": cycles.medium_count,
            "low_count": cycles.low_count,
        },
        "health_dashboard": health.to_dict(),
    }


@router.get("/repos/{repo_id}/technical-debt", response_model=TechnicalDebtResponse)
def get_technical_debt(
    repo_id: str,
    max_issues: int = 50,
    db: Session = Depends(get_db),
):
    """
    Detect technical debt in a repository.
    
    Identifies:
    - Large files (god files)
    - High coupling
    - Complex files
    - Missing documentation
    - Potential dead code
    
    Returns a debt score (0-100, higher = more debt).
    """
    repository_service = RepositoryService(db)
    repository = repository_service.get_repository(repo_id)
    
    if not repository:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    detector = TechnicalDebtDetector(db)
    report = detector.detect_debt(repo_id, max_issues=max_issues)
    
    return TechnicalDebtResponse(
        repository_id=repo_id,
        total_issues=report.total_issues,
        issues=[
            {
                "issue_type": issue.issue_type,
                "severity": issue.severity,
                "file_id": issue.file_id,
                "file_path": issue.file_path,
                "description": issue.description,
                "recommendation": issue.recommendation,
                "metrics": issue.metrics,
            }
            for issue in report.issues
        ],
        debt_score=report.debt_score,
        severity_breakdown={
            "critical": report.critical_count,
            "high": report.high_count,
            "medium": report.medium_count,
            "low": report.low_count,
        },
        summary_by_type=report.summary_by_type,
    )
