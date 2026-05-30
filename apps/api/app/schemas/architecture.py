"""
API schemas for architecture scoring, circular dependencies, and health dashboard.
"""

from pydantic import BaseModel, Field
from typing import Any


# Architecture Scoring Schemas

class ArchitectureScoreResponse(BaseModel):
    """Response schema for architecture quality score."""
    repository_id: str
    score: float = Field(..., ge=0.0, le=10.0, description="Overall architecture score (0-10)")
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    breakdown: dict[str, float] = Field(
        default_factory=dict,
        description="Dimension scores: modularity, separation_of_concerns, coupling, cohesion, entry_points, test_coverage"
    )
    
    class Config:
        json_schema_extra = {
            "example": {
                "repository_id": "repo-123",
                "score": 8.4,
                "strengths": ["Well-organized module structure", "Clear separation of concerns"],
                "weaknesses": ["High coupling between components"],
                "recommendations": ["Reduce dependencies between modules using interfaces/abstractions"],
                "breakdown": {
                    "modularity": 9.0,
                    "separation_of_concerns": 8.5,
                    "coupling": 6.5,
                    "cohesion": 8.0,
                    "entry_points": 8.0,
                    "test_coverage": 7.5
                }
            }
        }


# Circular Dependency Schemas

class CycleItem(BaseModel):
    """Represents a single circular dependency cycle."""
    files: list[str] = Field(description="File paths in cycle order")
    file_ids: list[str]
    severity: str = Field(description="critical, high, medium, or low")
    length: int
    cycle_str: str = Field(description="Human-readable cycle string like 'A → B → C → A'")
    
    class Config:
        json_schema_extra = {
            "example": {
                "files": ["auth/service.py", "user/service.py", "permissions/service.py"],
                "file_ids": ["file-1", "file-2", "file-3"],
                "severity": "high",
                "length": 3,
                "cycle_str": "auth/service.py → user/service.py → permissions/service.py → auth/service.py"
            }
        }


class CircularDependencyResponse(BaseModel):
    """Response schema for circular dependency analysis."""
    repository_id: str
    total_cycles: int
    cycles: list[CycleItem] = Field(default_factory=list)
    affected_files: list[str] = Field(default_factory=list)
    affected_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    
    class Config:
        json_schema_extra = {
            "example": {
                "repository_id": "repo-123",
                "total_cycles": 2,
                "cycles": [],
                "affected_files": ["auth/service.py", "user/service.py"],
                "affected_count": 2,
                "critical_count": 0,
                "high_count": 1,
                "medium_count": 1,
                "low_count": 0
            }
        }


# Health Dashboard Schemas

class HealthScoreBreakdown(BaseModel):
    """Breakdown of a health score component."""
    score: float
    breakdown: dict[str, Any] = Field(default_factory=dict)


class HealthSummary(BaseModel):
    """Summary statistics for health dashboard."""
    total_files: int
    total_lines: int
    test_ratio: float
    avg_file_complexity: float
    risk_distribution: dict[str, int]


class HealthDashboardResponse(BaseModel):
    """Response schema for comprehensive health dashboard."""
    repository_id: str
    scores: dict[str, float] = Field(
        description="Scores: code_quality, architecture_health, dependency_health, documentation_coverage, overall_health"
    )
    breakdowns: dict[str, dict[str, Any]] = Field(
        description="Detailed breakdowns for each score category"
    )
    summary: HealthSummary
    
    class Config:
        json_schema_extra = {
            "example": {
                "repository_id": "repo-123",
                "scores": {
                    "code_quality": 82.5,
                    "architecture_health": 76.0,
                    "dependency_health": 90.0,
                    "documentation_coverage": 42.0,
                    "overall_health": 75.8
                },
                "breakdowns": {
                    "code_quality": {
                        "score": 82.5,
                        "test_coverage": "Good test coverage",
                        "risk_profile": "Acceptable risk profile"
                    },
                    "architecture": {
                        "architecture_score": 7.6,
                        "strengths": ["Modular design"],
                        "weaknesses": ["Tight coupling"]
                    },
                    "dependencies": {
                        "avg_dependencies_per_file": 5.2,
                        "circular_deps": "No circular dependencies"
                    },
                    "documentation": {
                        "doc_files": "Moderate documentation (12 files)"
                    }
                },
                "summary": {
                    "total_files": 245,
                    "total_lines": 45230,
                    "test_ratio": 0.18,
                    "avg_file_complexity": 184.6,
                    "risk_distribution": {"critical": 2, "high": 8, "medium": 25, "low": 210}
                }
            }
        }


# Combined Overview Enhancement Schema

class EnhancedOverviewResponse(BaseModel):
    """Enhanced overview with architecture score and circular dependencies."""
    repository_id: str
    architecture_score: ArchitectureScoreResponse | None = None
    circular_dependencies: CircularDependencyResponse | None = None
    health_dashboard: HealthDashboardResponse | None = None


# Technical Debt Schemas

class TechnicalDebtIssueItem(BaseModel):
    """Represents a single technical debt issue."""
    issue_type: str
    severity: str
    file_id: str | None
    file_path: str | None
    description: str
    recommendation: str
    metrics: dict[str, Any] = Field(default_factory=dict)


class TechnicalDebtResponse(BaseModel):
    """Response schema for technical debt analysis."""
    repository_id: str
    total_issues: int
    issues: list[TechnicalDebtIssueItem]
    debt_score: float
    severity_breakdown: dict[str, int]
    summary_by_type: dict[str, int]
    
    class Config:
        json_schema_extra = {
            "example": {
                "repository_id": "repo-123",
                "total_issues": 8,
                "issues": [],
                "debt_score": 45.0,
                "severity_breakdown": {
                    "critical": 1,
                    "high": 2,
                    "medium": 3,
                    "low": 2
                },
                "summary_by_type": {
                    "large_file": 3,
                    "high_coupling": 2,
                    "dead_code": 3
                }
            }
        }
