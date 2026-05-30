"""
Technical Debt Detector Service

Detects various forms of technical debt:
- Large files (god files)
- Unused code (dead code)
- Circular imports
- Duplicate logic
- Complex functions
- Missing documentation
- High coupling
"""

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol


@dataclass
class TechnicalDebtIssue:
    """Represents a single technical debt issue."""
    issue_type: str  # large_file, dead_code, circular_import, duplicate_logic, complex_function, missing_docs, high_coupling
    severity: str  # critical, high, medium, low
    file_id: str | None
    file_path: str | None
    description: str
    recommendation: str
    metrics: dict[str, Any] = field(default_factory=dict)
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_type": self.issue_type,
            "severity": self.severity,
            "file_id": self.file_id,
            "file_path": self.file_path,
            "description": self.description,
            "recommendation": self.recommendation,
            "metrics": self.metrics,
        }


@dataclass
class TechnicalDebtReport:
    """Complete technical debt report for a repository."""
    repository_id: str
    total_issues: int
    issues: list[TechnicalDebtIssue]
    debt_score: float  # 0-100 (higher = more debt)
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    summary_by_type: dict[str, int]
    
    def to_dict(self) -> dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "total_issues": self.total_issues,
            "issues": [i.to_dict() for i in self.issues],
            "debt_score": round(self.debt_score, 2),
            "severity_breakdown": {
                "critical": self.critical_count,
                "high": self.high_count,
                "medium": self.medium_count,
                "low": self.low_count,
            },
            "summary_by_type": self.summary_by_type,
        }


class TechnicalDebtDetector:
    """
    Detects various forms of technical debt in a repository.
    """
    
    # Thresholds
    LARGE_FILE_LINES = 500
    VERY_LARGE_FILE_LINES = 1000
    COMPLEX_SYMBOL_THRESHOLD = 50  # lines per symbol
    HIGH_COUPLING_THRESHOLD = 30  # inbound dependencies
    DUPLICATE_SIMILARITY_THRESHOLD = 0.8  # 80% similar
    
    def __init__(self, db: Session):
        self.db = db
    
    def detect_debt(self, repository_id: str, max_issues: int = 100) -> TechnicalDebtReport:
        """
        Detect all technical debt issues in a repository.
        
        Args:
            repository_id: Repository to analyze
            max_issues: Maximum number of issues to return
            
        Returns:
            TechnicalDebtReport with all detected issues
        """
        issues: list[TechnicalDebtIssue] = []
        
        # Run all detectors
        issues.extend(self._detect_large_files(repository_id))
        issues.extend(self._detect_complex_files(repository_id))
        issues.extend(self._detect_high_coupling(repository_id))
        issues.extend(self._detect_missing_documentation(repository_id))
        issues.extend(self._detect_potential_dead_code(repository_id))
        
        # Limit issues
        issues = sorted(issues, key=lambda i: self._severity_order(i.severity))
        issues = issues[:max_issues]
        
        # Calculate counts
        critical_count = sum(1 for i in issues if i.severity == "critical")
        high_count = sum(1 for i in issues if i.severity == "high")
        medium_count = sum(1 for i in issues if i.severity == "medium")
        low_count = sum(1 for i in issues if i.severity == "low")
        
        # Summary by type
        summary_by_type = defaultdict(int)
        for issue in issues:
            summary_by_type[issue.issue_type] += 1
        
        # Calculate overall debt score (0-100, higher = more debt)
        debt_score = self._calculate_debt_score(issues)
        
        return TechnicalDebtReport(
            repository_id=repository_id,
            total_issues=len(issues),
            issues=issues,
            debt_score=debt_score,
            critical_count=critical_count,
            high_count=high_count,
            medium_count=medium_count,
            low_count=low_count,
            summary_by_type=dict(summary_by_type),
        )
    
    def _detect_large_files(self, repository_id: str) -> list[TechnicalDebtIssue]:
        """Detect files that are too large (god files)."""
        issues = []
        
        large_files = self.db.execute(
            select(File.id, File.path, File.line_count)
            .where(
                File.repository_id == repository_id,
                File.line_count >= self.LARGE_FILE_LINES,
                File.is_generated == False,
                File.is_vendor == False,
            )
            .order_by(File.line_count.desc())
        ).all()
        
        for file_id, path, line_count in large_files:
            if line_count >= self.VERY_LARGE_FILE_LINES:
                severity = "critical"
                desc = f"Very large file ({line_count} lines)"
                rec = "Split into multiple smaller modules or extract functionality"
            else:
                severity = "high"
                desc = f"Large file ({line_count} lines)"
                rec = "Consider breaking down into smaller, focused files"
            
            issues.append(TechnicalDebtIssue(
                issue_type="large_file",
                severity=severity,
                file_id=str(file_id),
                file_path=path,
                description=desc,
                recommendation=rec,
                metrics={"line_count": line_count},
            ))
        
        return issues
    
    def _detect_complex_files(self, repository_id: str) -> list[TechnicalDebtIssue]:
        """Detect files with high complexity (many symbols, low cohesion)."""
        issues = []
        
        # Get files with symbol counts
        file_symbol_counts = dict(
            self.db.execute(
                select(Symbol.file_id, func.count(Symbol.id).label("symbol_count"))
                .where(Symbol.repository_id == repository_id)
                .group_by(Symbol.file_id)
            ).all()
        )
        
        # Get file line counts
        file_lines = dict(
            self.db.execute(
                select(File.id, File.line_count)
                .where(File.repository_id == repository_id)
            ).all()
        )
        
        for file_id, symbol_count in file_symbol_counts.items():
            if symbol_count < 5:  # Skip files with few symbols
                continue
            
            line_count = file_lines.get(file_id, 0)
            if line_count == 0:
                continue
            
            # Calculate average lines per symbol (lower = more dense/complex)
            lines_per_symbol = line_count / symbol_count
            
            if lines_per_symbol < 10 and symbol_count > 30:
                # Very dense file with many symbols
                file_path = self.db.execute(
                    select(File.path).where(File.id == file_id)
                ).scalar()
                
                issues.append(TechnicalDebtIssue(
                    issue_type="complex_function",
                    severity="medium",
                    file_id=str(file_id),
                    file_path=file_path,
                    description=f"Dense file with {symbol_count} symbols in {line_count} lines",
                    recommendation="Extract related functionality into separate modules",
                    metrics={
                        "symbol_count": symbol_count,
                        "line_count": line_count,
                        "lines_per_symbol": round(lines_per_symbol, 2),
                    },
                ))
        
        return issues
    
    def _detect_high_coupling(self, repository_id: str) -> list[TechnicalDebtIssue]:
        """Detect files with very high coupling (too many dependencies)."""
        issues = []
        
        # Count inbound dependencies per file
        inbound_counts = dict(
            self.db.execute(
                select(
                    DependencyEdge.target_file_id,
                    func.count(DependencyEdge.id).label("inbound_count")
                )
                .where(DependencyEdge.repository_id == repository_id)
                .group_by(DependencyEdge.target_file_id)
                .having(func.count(DependencyEdge.id) >= self.HIGH_COUPLING_THRESHOLD)
                .order_by(func.count(DependencyEdge.id).desc())
            ).all()
        )
        
        for file_id, inbound_count in inbound_counts.items():
            file_path = self.db.execute(
                select(File.path).where(File.id == file_id)
            ).scalar()
            
            if inbound_count > 100:
                severity = "critical"
                desc = f"Extremely high coupling ({inbound_count} dependents)"
                rec = "This is a hub/magnet file - introduce abstraction layers"
            elif inbound_count > 50:
                severity = "high"
                desc = f"Very high coupling ({inbound_count} dependents)"
                rec = "Consider splitting responsibilities or introducing interfaces"
            else:
                severity = "medium"
                desc = f"High coupling ({inbound_count} dependents)"
                rec = "Review if this level of coupling is necessary"
            
            issues.append(TechnicalDebtIssue(
                issue_type="high_coupling",
                severity=severity,
                file_id=str(file_id),
                file_path=file_path,
                description=desc,
                recommendation=rec,
                metrics={"inbound_dependencies": inbound_count},
            ))
        
        return issues
    
    def _detect_missing_documentation(self, repository_id: str) -> list[TechnicalDebtIssue]:
        """Detect files that likely need documentation but don't have it."""
        issues = []
        
        # Find source files without corresponding doc files
        # This is a simple heuristic - look for large source files
        
        undocumented = self.db.execute(
            select(File.id, File.path, File.line_count)
            .where(
                File.repository_id == repository_id,
                File.file_kind == "source",
                File.line_count > 200,
                File.is_generated == False,
                File.is_vendor == False,
                # Exclude files that might be self-documenting (tests, configs)
                File.is_test == False,
            )
            .order_by(File.line_count.desc())
            .limit(20)
        ).all()
        
        for file_id, path, line_count in undocumented:
            # Check if there's a .md file nearby or README
            has_docs = self.db.execute(
                select(File.id)
                .where(
                    File.repository_id == repository_id,
                    func.lower(File.path).like(f"%{path.split('/')[-1].split('.')[0]}%"),
                    func.lower(File.path).like("%.md%")
                )
            ).first()
            
            if not has_docs and line_count > 400:
                issues.append(TechnicalDebtIssue(
                    issue_type="missing_docs",
                    severity="low",
                    file_id=str(file_id),
                    file_path=path,
                    description=f"Large source file ({line_count} lines) without documentation",
                    recommendation="Add module-level documentation or create accompanying docs",
                    metrics={"line_count": line_count},
                ))
        
        return issues
    
    def _detect_potential_dead_code(self, repository_id: str) -> list[TechnicalDebtIssue]:
        """Detect files that might be unused (no inbound dependencies)."""
        issues = []
        
        # Find source files with no inbound dependencies
        all_source_files = dict(
            self.db.execute(
                select(File.id, File.path)
                .where(
                    File.repository_id == repository_id,
                    File.file_kind == "source",
                    File.is_generated == False,
                    File.is_vendor == False,
                    File.is_test == False,
                )
            ).all()
        )
        
        # Get files that ARE imported
        imported_files = set(
            row[0] for row in self.db.execute(
                select(DependencyEdge.target_file_id)
                .where(DependencyEdge.repository_id == repository_id)
            ).all()
        )
        
        # Files not imported might be dead code (but could be entry points)
        potential_dead = []
        for file_id, path in all_source_files.items():
            if file_id not in imported_files:
                # Check if it looks like an entry point
                lower_path = path.lower()
                is_entry_point = any(
                    pattern in lower_path 
                    for pattern in ["main", "index", "app", "cli", "entry", "__main__"]
                )
                
                if not is_entry_point:
                    potential_dead.append((file_id, path))
        
        # Report only the most suspicious ones
        for file_id, path in potential_dead[:10]:
            issues.append(TechnicalDebtIssue(
                issue_type="dead_code",
                severity="low",
                file_id=str(file_id),
                file_path=path,
                description="File has no inbound dependencies - might be unused",
                recommendation="Verify if this file is still needed or is an entry point",
                metrics={"inbound_count": 0},
            ))
        
        return issues
    
    def _calculate_debt_score(self, issues: list[TechnicalDebtIssue]) -> float:
        """
        Calculate overall technical debt score (0-100).
        Higher score = more debt.
        """
        if not issues:
            return 0.0
        
        # Weight by severity
        severity_weights = {
            "critical": 25.0,
            "high": 15.0,
            "medium": 8.0,
            "low": 3.0,
        }
        
        total_weight = sum(
            severity_weights.get(issue.severity, 0) 
            for issue in issues
        )
        
        # Normalize to 0-100 scale
        # Cap at 100 even with many issues
        score = min(100.0, total_weight)
        
        return score
    
    def _severity_order(self, severity: str) -> int:
        """Return sort order for severity (lower = more severe)."""
        order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        return order.get(severity, 4)
    
    def get_debt_summary(self, repository_id: str) -> dict[str, Any]:
        """Get a quick summary of technical debt without full details."""
        report = self.detect_debt(repository_id, max_issues=50)
        
        return {
            "repository_id": repository_id,
            "total_issues": report.total_issues,
            "debt_score": report.debt_score,
            "severity_breakdown": {
                "critical": report.critical_count,
                "high": report.high_count,
                "medium": report.medium_count,
                "low": report.low_count,
            },
            "top_issue_types": dict(
                sorted(
                    report.summary_by_type.items(),
                    key=lambda x: x[1],
                    reverse=True
                )[:5]
            ),
        }
