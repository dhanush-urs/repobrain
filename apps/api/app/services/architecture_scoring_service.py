"""
Architecture Quality Scoring Service

Computes an overall architecture quality score (0-10) with strengths and weaknesses.
Analyzes modularity, separation of concerns, coupling, cohesion, and best practices.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol


@dataclass
class ArchitectureScore:
    score: float
    strengths: list[str]
    weaknesses: list[str]
    breakdown: dict[str, float]
    recommendations: list[str]


class ArchitectureScoringService:
    """
    Evaluates repository architecture quality on a 0-10 scale.
    
    Scoring dimensions:
    - Modularity (0-10): How well code is separated into modules
    - Separation of Concerns (0-10): Clear boundaries between layers
    - Coupling (0-10): Low inter-dependency between modules
    - Cohesion (0-10): Related functionality grouped together
    - Entry Points (0-10): Clear application entry points
    - Test Coverage (0-10): Presence of tests
    """
    
    def __init__(self, db: Session):
        self.db = db
    
    def compute_architecture_score(self, repository_id: str) -> ArchitectureScore:
        """Compute overall architecture quality score."""
        
        # Gather metrics
        metrics = self._gather_metrics(repository_id)
        
        # Compute dimension scores
        modularity_score = self._compute_modularity_score(metrics)
        separation_score = self._compute_separation_score(metrics)
        coupling_score = self._compute_coupling_score(metrics)
        cohesion_score = self._compute_cohesion_score(metrics)
        entrypoints_score = self._compute_entrypoints_score(metrics)
        test_coverage_score = self._compute_test_coverage_score(metrics)
        
        # Weighted average
        weights = {
            "modularity": 0.20,
            "separation": 0.20,
            "coupling": 0.20,
            "cohesion": 0.15,
            "entrypoints": 0.15,
            "test_coverage": 0.10,
        }
        
        overall_score = (
            modularity_score * weights["modularity"] +
            separation_score * weights["separation"] +
            coupling_score * weights["coupling"] +
            cohesion_score * weights["cohesion"] +
            entrypoints_score * weights["entrypoints"] +
            test_coverage_score * weights["test_coverage"]
        )
        
        overall_score = round(min(10.0, max(0.0, overall_score)), 1)
        
        # Generate strengths and weaknesses
        strengths = []
        weaknesses = []
        recommendations = []
        
        dimension_scores = {
            "modularity": modularity_score,
            "separation": separation_score,
            "coupling": coupling_score,
            "cohesion": cohesion_score,
            "entrypoints": entrypoints_score,
            "test_coverage": test_coverage_score,
        }
        
        for dim, score in dimension_scores.items():
            if score >= 8.0:
                strengths.append(self._get_strength_text(dim, score))
            elif score < 5.0:
                weaknesses.append(self._get_weakness_text(dim, score))
                recommendations.append(self._get_recommendation_text(dim, score))
        
        return ArchitectureScore(
            score=overall_score,
            strengths=strengths,
            weaknesses=weaknesses,
            recommendations=recommendations,
            breakdown={
                "modularity": round(modularity_score, 2),
                "separation_of_concerns": round(separation_score, 2),
                "coupling": round(coupling_score, 2),
                "cohesion": round(cohesion_score, 2),
                "entry_points": round(entrypoints_score, 2),
                "test_coverage": round(test_coverage_score, 2),
            }
        )
    
    def _gather_metrics(self, repository_id: str) -> dict[str, Any]:
        """Gather all metrics needed for scoring."""
        
        # File counts by kind
        file_counts = dict(
            self.db.execute(
                select(File.file_kind, func.count(File.id))
                .where(File.repository_id == repository_id)
                .group_by(File.file_kind)
            ).all()
        )
        
        total_files = sum(file_counts.values())
        
        # Language distribution
        language_dist = dict(
            self.db.execute(
                select(File.language, func.count(File.id))
                .where(File.repository_id == repository_id)
                .group_by(File.language)
            ).all()
        )
        
        # Directory depth analysis
        dir_depths = self.db.execute(
            select(File.path).where(File.repository_id == repository_id)
        ).all()
        
        avg_depth = 0
        max_depth = 0
        if dir_depths:
            depths = [len(f[0].split('/')) for f in dir_depths if f[0]]
            if depths:
                avg_depth = sum(depths) / len(depths)
                max_depth = max(depths)
        
        # Dependency metrics
        edge_count = self.db.execute(
            select(func.count(DependencyEdge.id))
            .where(DependencyEdge.repository_id == repository_id)
        ).scalar() or 0
        
        # Inbound/outbound per file
        file_ids = [f[0] for f in self.db.execute(
            select(File.id).where(File.repository_id == repository_id)
        ).all()]
        
        inbound_counts = dict(
            self.db.execute(
                select(DependencyEdge.target_file_id, func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.target_file_id.in_(file_ids) if file_ids else False
                )
                .group_by(DependencyEdge.target_file_id)
            ).all() if file_ids else []
        )
        
        outbound_counts = dict(
            self.db.execute(
                select(DependencyEdge.source_file_id, func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.source_file_id.in_(file_ids) if file_ids else False
                )
                .group_by(DependencyEdge.source_file_id)
            ).all() if file_ids else []
        )
        
        # Symbol counts
        symbol_counts = dict(
            self.db.execute(
                select(Symbol.file_id, func.count(Symbol.id))
                .where(Symbol.repository_id == repository_id)
                .group_by(Symbol.file_id)
            ).all()
        )
        
        return {
            "total_files": total_files,
            "file_counts": file_counts,
            "language_dist": language_dist,
            "avg_depth": avg_depth,
            "max_depth": max_depth,
            "edge_count": edge_count,
            "inbound_counts": inbound_counts,
            "outbound_counts": outbound_counts,
            "symbol_counts": symbol_counts,
        }
    
    def _compute_modularity_score(self, metrics: dict[str, Any]) -> float:
        """Score based on how well code is modularized."""
        score = 5.0  # Base score
        
        file_counts = metrics["file_counts"]
        total = metrics["total_files"]
        
        if total == 0:
            return 5.0
        
        # Good sign: multiple directories/files
        source_files = file_counts.get("source", 0)
        if source_files > 10:
            score += 2.0
        elif source_files > 5:
            score += 1.0
        
        # Good sign: config files present
        if file_counts.get("config", 0) > 0:
            score += 1.0
        
        # Penalty: too many files in root (flat structure)
        # This is approximated by avg depth
        if metrics["avg_depth"] < 2:
            score -= 2.0
        elif metrics["avg_depth"] < 3:
            score -= 1.0
        elif metrics["avg_depth"] > 8:
            score -= 1.0  # Too deep also bad
        
        # Good sign: presence of module/package files
        if any(lang in metrics["language_dist"] for lang in ["Python", "TypeScript", "JavaScript"]):
            score += 1.0
        
        return min(10.0, max(0.0, score))
    
    def _compute_separation_score(self, metrics: dict[str, Any]) -> float:
        """Score based on separation of concerns (layers)."""
        score = 5.0
        
        file_counts = metrics["file_counts"]
        
        # Check for common layer patterns
        has_controllers = any(
            "controller" in str(k).lower() for k in file_counts.keys()
        )
        has_services = file_counts.get("source", 0) > 5  # Assume services exist
        has_models = file_counts.get("source", 0) > 3
        
        if has_controllers:
            score += 1.5
        if has_services:
            score += 1.5
        if has_models:
            score += 1.0
        
        # Check for mixed concerns (penalty)
        # If very few files but many languages, might be poorly organized
        if len(metrics["language_dist"]) > 5 and metrics["total_files"] < 20:
            score -= 2.0
        
        return min(10.0, max(0.0, score))
    
    def _compute_coupling_score(self, metrics: dict[str, Any]) -> float:
        """Score based on coupling (lower dependencies = better)."""
        score = 7.0  # Start high
        
        total_files = metrics["total_files"]
        edge_count = metrics["edge_count"]
        
        if total_files == 0:
            return 7.0
        
        # Average dependencies per file
        avg_deps = edge_count / total_files if total_files > 0 else 0
        
        if avg_deps > 20:
            score -= 4.0  # Very high coupling
        elif avg_deps > 10:
            score -= 2.5
        elif avg_deps > 5:
            score -= 1.0
        elif avg_deps < 2:
            score += 1.5  # Low coupling is good
        
        # Check for hub files (files with very high inbound)
        inbound_counts = metrics["inbound_counts"]
        if inbound_counts:
            max_inbound = max(inbound_counts.values())
            if max_inbound > 50:
                score -= 2.0  # Hub/monolith pattern
            elif max_inbound > 20:
                score -= 1.0
        
        return min(10.0, max(0.0, score))
    
    def _compute_cohesion_score(self, metrics: dict[str, Any]) -> float:
        """Score based on cohesion (related things together)."""
        score = 6.0
        
        # Approximation: files with moderate symbol counts are cohesive
        symbol_counts = metrics["symbol_counts"]
        
        if not symbol_counts:
            return 6.0
        
        values = list(symbol_counts.values())
        avg_symbols = sum(values) / len(values) if values else 0
        
        # Files with 5-50 symbols are reasonably cohesive
        if 10 <= avg_symbols <= 30:
            score += 2.5
        elif 5 <= avg_symbols <= 50:
            score += 1.5
        elif avg_symbols > 100:
            score -= 2.0  # God files
        elif avg_symbols < 3:
            score -= 1.0  # Too fragmented
        
        return min(10.0, max(0.0, score))
    
    def _compute_entrypoints_score(self, metrics: dict[str, Any]) -> float:
        """Score based on clear entry points."""
        score = 5.0
        
        # Check for common entry point patterns
        # This would need actual path analysis, using approximation
        
        file_counts = metrics["file_counts"]
        
        # Has scripts/build files
        if file_counts.get("script", 0) > 0:
            score += 1.5
        if file_counts.get("build", 0) > 0:
            score += 1.5
        
        # Has main files (approximation)
        if metrics["total_files"] > 5:
            score += 2.0
        
        return min(10.0, max(0.0, score))
    
    def _compute_test_coverage_score(self, metrics: dict[str, Any]) -> float:
        """Score based on test presence."""
        score = 3.0  # Base low score
        
        file_counts = metrics["file_counts"]
        total = metrics["total_files"]
        
        if total == 0:
            return 3.0
        
        test_files = file_counts.get("test", 0)
        test_ratio = test_files / total if total > 0 else 0
        
        if test_ratio > 0.3:
            score = 9.0
        elif test_ratio > 0.2:
            score = 7.5
        elif test_ratio > 0.1:
            score = 6.0
        elif test_ratio > 0.05:
            score = 4.5
        
        return min(10.0, max(0.0, score))
    
    def _get_strength_text(self, dimension: str, score: float) -> str:
        """Generate strength description."""
        texts = {
            "modularity": "Well-organized module structure",
            "separation": "Clear separation of concerns",
            "coupling": "Low coupling between components",
            "cohesion": "High cohesion within modules",
            "entrypoints": "Clear application entry points",
            "test_coverage": "Good test coverage",
        }
        return texts.get(dimension, f"Strong {dimension}")
    
    def _get_weakness_text(self, dimension: str, score: float) -> str:
        """Generate weakness description."""
        texts = {
            "modularity": "Poor module organization",
            "separation": "Mixed concerns across layers",
            "coupling": "High coupling between components",
            "cohesion": "Low cohesion, scattered logic",
            "entrypoints": "Unclear entry points",
            "test_coverage": "Insufficient test coverage",
        }
        return texts.get(dimension, f"Weak {dimension}")
    
    def _get_recommendation_text(self, dimension: str, score: float) -> str:
        """Generate recommendation."""
        texts = {
            "modularity": "Consider organizing code into clearer modules/packages",
            "separation": "Introduce clear layer boundaries (controllers, services, repositories)",
            "coupling": "Reduce dependencies between modules using interfaces/abstractions",
            "cohesion": "Group related functionality together, split large files",
            "entrypoints": "Define explicit main/entry files for applications",
            "test_coverage": "Add unit and integration tests for critical paths",
        }
        return texts.get(dimension, f"Improve {dimension}")
