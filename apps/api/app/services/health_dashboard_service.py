"""
Repository Health Dashboard Service

Aggregates multiple metrics into a comprehensive health dashboard.
Provides overall health scores for code quality, architecture, dependencies, and documentation.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge
from app.services.risk_service import RiskService
from app.services.architecture_scoring_service import ArchitectureScoringService


@dataclass
class HealthMetrics:
    """Overall repository health metrics."""
    code_quality_score: float  # 0-100
    architecture_health_score: float  # 0-100
    dependency_health_score: float  # 0-100
    documentation_coverage_score: float  # 0-100
    overall_health_score: float  # 0-100
    
    # Detailed breakdowns
    code_quality_breakdown: dict[str, Any]
    architecture_breakdown: dict[str, Any]
    dependency_breakdown: dict[str, Any]
    documentation_breakdown: dict[str, Any]
    
    # Summary stats
    total_files: int
    total_lines: int
    test_ratio: float
    avg_file_complexity: float
    risk_distribution: dict[str, int]
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "scores": {
                "code_quality": round(self.code_quality_score, 1),
                "architecture_health": round(self.architecture_health_score, 1),
                "dependency_health": round(self.dependency_health_score, 1),
                "documentation_coverage": round(self.documentation_coverage_score, 1),
                "overall_health": round(self.overall_health_score, 1),
            },
            "breakdowns": {
                "code_quality": self.code_quality_breakdown,
                "architecture": self.architecture_breakdown,
                "dependencies": self.dependency_breakdown,
                "documentation": self.documentation_breakdown,
            },
            "summary": {
                "total_files": self.total_files,
                "total_lines": self.total_lines,
                "test_ratio": round(self.test_ratio, 3),
                "avg_file_complexity": round(self.avg_file_complexity, 2),
                "risk_distribution": self.risk_distribution,
            }
        }


class HealthDashboardService:
    """
    Aggregates repository health metrics into a unified dashboard.
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def compute_health_dashboard(self, repository_id: str) -> HealthMetrics:
        """Compute comprehensive health dashboard for a repository."""
        
        # Gather base metrics
        base_metrics = self._gather_base_metrics(repository_id)
        
        # Compute individual health scores
        code_quality = self._compute_code_quality(repository_id, base_metrics)
        architecture_health = self._compute_architecture_health(repository_id, base_metrics)
        dependency_health = self._compute_dependency_health(repository_id, base_metrics)
        documentation_coverage = self._compute_documentation_coverage(repository_id, base_metrics)
        
        # Weighted overall score
        overall = (
            code_quality["score"] * 0.30 +
            architecture_health["score"] * 0.30 +
            dependency_health["score"] * 0.25 +
            documentation_coverage["score"] * 0.15
        )
        
        return HealthMetrics(
            code_quality_score=code_quality["score"],
            architecture_health_score=architecture_health["score"],
            dependency_health_score=dependency_health["score"],
            documentation_coverage_score=documentation_coverage["score"],
            overall_health_score=overall,
            code_quality_breakdown=code_quality["breakdown"],
            architecture_breakdown=architecture_health["breakdown"],
            dependency_breakdown=dependency_health["breakdown"],
            documentation_breakdown=documentation_coverage["breakdown"],
            total_files=base_metrics["total_files"],
            total_lines=base_metrics["total_lines"],
            test_ratio=base_metrics["test_ratio"],
            avg_file_complexity=base_metrics["avg_complexity"],
            risk_distribution=base_metrics["risk_distribution"],
        )
    
    def _gather_base_metrics(self, repository_id: str) -> dict[str, Any]:
        """Gather basic repository metrics."""
        
        # File counts and line counts
        file_stats = self.db.execute(
            select(
                func.count(File.id),
                func.sum(File.line_count).label("total_lines"),
            )
            .where(File.repository_id == repository_id)
        ).first()
        
        total_files = file_stats[0] or 0
        total_lines = file_stats[1] or 0
        
        # File kind distribution
        kind_dist = dict(
            self.db.execute(
                select(File.file_kind, func.count(File.id))
                .where(File.repository_id == repository_id)
                .group_by(File.file_kind)
            ).all()
        )
        
        # Test ratio
        test_files = kind_dist.get("test", 0)
        test_ratio = test_files / total_files if total_files > 0 else 0
        
        # Average complexity (using line count as proxy)
        avg_line_count = total_lines / total_files if total_files > 0 else 0
        
        # Get risk distribution from risk service
        risk_service = RiskService(self.db)
        hotspots = risk_service.get_hotspots(repository_id, limit=1000)
        
        risk_dist = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        for hotspot in hotspots:
            level = hotspot.get("risk_level", "low")
            risk_dist[level] = risk_dist.get(level, 0) + 1
        
        return {
            "total_files": total_files,
            "total_lines": total_lines,
            "kind_dist": kind_dist,
            "test_ratio": test_ratio,
            "avg_complexity": avg_line_count,
            "risk_distribution": risk_dist,
        }
    
    def _compute_code_quality(
        self, 
        repository_id: str, 
        metrics: dict[str, Any]
    ) -> dict[str, Any]:
        """Compute code quality score (0-100)."""
        
        score = 70.0  # Base score
        breakdown = {}
        
        # Factor 1: Generated/vendor files ratio (lower is better)
        kind_dist = metrics["kind_dist"]
        total = metrics["total_files"]
        
        if total > 0:
            vendor_ratio = (kind_dist.get("vendor", 0) + kind_dist.get("generated", 0)) / total
            if vendor_ratio < 0.1:
                score += 10.0
                breakdown["vendor_impact"] = "Low vendor/generated code"
            elif vendor_ratio > 0.5:
                score -= 20.0
                breakdown["vendor_impact"] = "High vendor/generated code"
            else:
                breakdown["vendor_impact"] = "Moderate vendor/generated code"
        
        # Factor 2: Test coverage
        test_ratio = metrics["test_ratio"]
        if test_ratio > 0.3:
            score += 15.0
            breakdown["test_coverage"] = "Excellent test coverage"
        elif test_ratio > 0.2:
            score += 10.0
            breakdown["test_coverage"] = "Good test coverage"
        elif test_ratio > 0.1:
            score += 5.0
            breakdown["test_coverage"] = "Moderate test coverage"
        else:
            score -= 10.0
            breakdown["test_coverage"] = "Low test coverage"
        
        # Factor 3: Risk distribution
        risk_dist = metrics["risk_distribution"]
        total_risked = sum(risk_dist.values())
        
        if total_risked > 0:
            critical_ratio = risk_dist.get("critical", 0) / total_risked
            high_ratio = risk_dist.get("high", 0) / total_risked
            
            if critical_ratio > 0.2:
                score -= 20.0
                breakdown["risk_profile"] = "Many critical-risk files"
            elif high_ratio > 0.4:
                score -= 15.0
                breakdown["risk_profile"] = "Many high-risk files"
            else:
                breakdown["risk_profile"] = "Acceptable risk profile"
        
        # Factor 4: Average file size
        avg_complexity = metrics["avg_complexity"]
        if avg_complexity < 200:
            score += 5.0
            breakdown["file_size"] = "Good file sizes"
        elif avg_complexity > 500:
            score -= 10.0
            breakdown["file_size"] = "Files tend to be large"
        else:
            breakdown["file_size"] = "Moderate file sizes"
        
        breakdown["score"] = min(100.0, max(0.0, score))
        
        return {"score": min(100.0, max(0.0, score)), "breakdown": breakdown}
    
    def _compute_architecture_health(
        self, 
        repository_id: str, 
        metrics: dict[str, Any]
    ) -> dict[str, Any]:
        """Compute architecture health score (0-100)."""
        
        # Use architecture scoring service
        arch_service = ArchitectureScoringService(self.db)
        arch_score = arch_service.compute_architecture_score(repository_id)
        
        # Convert 0-10 scale to 0-100
        score = arch_score.score * 10.0
        
        breakdown = {
            "architecture_score": arch_score.score,
            "strengths": arch_score.strengths,
            "weaknesses": arch_score.weaknesses,
            "recommendations": arch_score.recommendations,
            "dimension_scores": arch_score.breakdown,
        }
        
        return {"score": score, "breakdown": breakdown}
    
    def _compute_dependency_health(
        self, 
        repository_id: str, 
        metrics: dict[str, Any]
    ) -> dict[str, Any]:
        """Compute dependency health score (0-100)."""
        
        score = 75.0  # Base score
        breakdown = {}
        
        total_files = metrics["total_files"]
        
        if total_files == 0:
            return {"score": 50.0, "breakdown": {"status": "No files to analyze"}}
        
        # Get dependency edge count
        edge_count = self.db.execute(
            select(func.count(DependencyEdge.id))
            .where(DependencyEdge.repository_id == repository_id)
        ).scalar() or 0
        
        avg_deps = edge_count / total_files
        
        # Factor 1: Average dependencies per file
        if avg_deps < 5:
            score += 10.0
            breakdown["dependency_density"] = "Low dependency density"
        elif avg_deps < 10:
            breakdown["dependency_density"] = "Moderate dependency density"
        elif avg_deps < 20:
            score -= 10.0
            breakdown["dependency_density"] = "High dependency density"
        else:
            score -= 20.0
            breakdown["dependency_density"] = "Very high dependency density"
        
        # Factor 2: Check for hub files (files with very high inbound)
        file_ids = [f[0] for f in self.db.execute(
            select(File.id).where(File.repository_id == repository_id)
        ).all()]
        
        if file_ids:
            max_inbound = self.db.execute(
                select(
                    DependencyEdge.target_file_id,
                    func.count(DependencyEdge.id).label("inbound_count")
                )
                .where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.target_file_id.in_(file_ids)
                )
                .group_by(DependencyEdge.target_file_id)
                .order_by(func.count(DependencyEdge.id).desc())
                .limit(1)
            ).first()
            
            if max_inbound and max_inbound[1] > 50:
                score -= 15.0
                breakdown["hub_files"] = f"Hub file detected ({max_inbound[1]} dependents)"
            elif max_inbound and max_inbound[1] > 20:
                score -= 5.0
                breakdown["hub_files"] = f"Potential hub file ({max_inbound[1]} dependents)"
            else:
                breakdown["hub_files"] = "No problematic hub files"
        
        # Factor 3: Circular dependencies (quick check)
        from app.services.circular_dependency_service import CircularDependencyDetector
        
        cycle_detector = CircularDependencyDetector(self.db)
        has_cycles = cycle_detector.has_cycles(repository_id)
        
        if has_cycles:
            score -= 15.0
            breakdown["circular_deps"] = "Circular dependencies detected"
        else:
            breakdown["circular_deps"] = "No circular dependencies"
        
        breakdown["avg_dependencies_per_file"] = round(avg_deps, 2)
        breakdown["total_edges"] = edge_count
        
        return {"score": min(100.0, max(0.0, score)), "breakdown": breakdown}
    
    def _compute_documentation_coverage(
        self, 
        repository_id: str, 
        metrics: dict[str, Any]
    ) -> dict[str, Any]:
        """Compute documentation coverage score (0-100)."""
        
        score = 50.0  # Start at middle
        breakdown = {}
        
        total_files = metrics["total_files"]
        
        if total_files == 0:
            return {"score": 50.0, "breakdown": {"status": "No files to analyze"}}
        
        # Look for documentation files
        doc_patterns = ["readme", "docs", "documentation", "contributing", "changelog"]
        
        doc_file_count = self.db.execute(
            select(func.count(File.id))
            .where(
                File.repository_id == repository_id,
                func.lower(File.path).like("%readme%") |
                func.lower(File.path).like("%docs%") |
                func.lower(File.path).like("%.md%")
            )
        ).scalar() or 0
        
        doc_ratio = doc_file_count / total_files
        
        if doc_ratio > 0.1:
            score += 25.0
            breakdown["doc_files"] = f"Good documentation presence ({doc_file_count} files)"
        elif doc_ratio > 0.05:
            score += 15.0
            breakdown["doc_files"] = f"Moderate documentation ({doc_file_count} files)"
        elif doc_file_count > 0:
            score += 5.0
            breakdown["doc_files"] = f"Minimal documentation ({doc_file_count} files)"
        else:
            score -= 10.0
            breakdown["doc_files"] = "No documentation files found"
        
        # Check for inline documentation (comments)
        # Approximation: look at symbol count vs line count
        symbol_stats = self.db.execute(
            select(
                func.count(Symbol.id).label("symbol_count"),
                func.sum(File.line_count).label("line_count")
            )
            .where(Symbol.repository_id == repository_id)
        ).first()
        
        if symbol_stats and symbol_stats[0] and symbol_stats[1]:
            symbol_density = symbol_stats[0] / symbol_stats[1]
            
            if symbol_density > 0.05:
                score += 15.0
                breakdown["symbol_density"] = "Good code structure"
            elif symbol_density > 0.02:
                breakdown["symbol_density"] = "Moderate code structure"
            else:
                score -= 5.0
                breakdown["symbol_density"] = "Low code structure"
        
        # Check for config files (indicates project setup docs)
        kind_dist = metrics["kind_dist"]
        if kind_dist.get("config", 0) > 0:
            score += 10.0
            breakdown["config_files"] = "Configuration files present"
        
        return {"score": min(100.0, max(0.0, score)), "breakdown": breakdown}
