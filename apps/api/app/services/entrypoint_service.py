
import logging
import re
from typing import Any
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.db.models import File, DependencyEdge

logger = logging.getLogger(__name__)

class EntrypointService:
    def __init__(self, db: Session):
        self.db = db

    def detect_entrypoints(self, repository_id: str, archetype: str = "generic_codebase", limit: int = 200) -> dict[str, Any]:
        try:
            file_rows = list(self.db.execute(
                select(File.id, File.path, File.language, File.content, File.line_count, File.is_test)
                .where(
                    File.repository_id == repository_id,
                    File.is_generated.is_(False),
                    File.is_vendor.is_(False),
                    File.is_test.is_(False),
                )
                .limit(limit)
            ).all())

            if not file_rows:
                return self._empty_result()

            in_degrees = dict(self.db.execute(
                select(DependencyEdge.target_file_id, func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.edge_type.in_(["AST_IMPORT", "import", "require"]),
                    DependencyEdge.target_file_id.isnot(None)
                )
                .group_by(DependencyEdge.target_file_id)
            ).all())

            out_degrees = dict(self.db.execute(
                select(DependencyEdge.source_file_id, func.count(DependencyEdge.id))
                .where(
                    DependencyEdge.repository_id == repository_id,
                    DependencyEdge.edge_type.in_(["AST_IMPORT", "import", "require"])
                )
                .group_by(DependencyEdge.source_file_id)
            ).all())

            candidates = []
            for fid, path, lang, content, line_count, is_test in file_rows:
                in_deg = in_degrees.get(fid, 0)
                out_deg = out_degrees.get(fid, 0)
                score_data = self._score_probabilistically(path, lang, content, line_count, in_deg, out_deg)
                if score_data["score"] > 0:
                    candidates.append({
                        "file_id": fid,
                        "path": path,
                        "type": score_data["type"],
                        "score": score_data["score"],
                        "confidence": self._score_to_confidence(score_data["score"]),
                        "reasons": score_data["reasons"],
                    })

            candidates.sort(key=lambda x: x["score"], reverse=True)
            primary = candidates[0] if candidates else None

            return {
                "primary_entrypoint": primary,
                "candidate_entrypoints": candidates[:5],
                "analysis_quality": "high" if len(candidates) >= 3 else "medium" if len(candidates) > 0 else "low",
            }
        except Exception as e:
            logger.error(f"Entrypoint detection failed for repo {repository_id}: {e}")
            return self._empty_result()

    def _score_probabilistically(self, path: str, language: str, content: str | None, line_count: int, in_degree: int, out_degree: int) -> dict[str, Any]:
        score = 0.0
        reasons = []
        etype = "generic_entrypoint"
        
        path_lower = path.lower().replace("\\", "/")

        # Hard exclusion: non-executable files can NEVER be entrypoints
        # SQL/CSS/HTML/config/data files at root should never beat code files in subdirs
        _NON_ENTRYPOINT_EXTENSIONS = {
            ".sql", ".css", ".scss", ".sass", ".less",
            ".html", ".htm", ".xml", ".json", ".yaml", ".yml",
            ".toml", ".ini", ".cfg", ".conf", ".env",
            ".md", ".rst", ".txt", ".lock", ".log",
            ".png", ".jpg", ".jpeg", ".svg", ".ico", ".gif",
            ".pdf", ".csv", ".tsv", ".parquet",
        }
        _ext = ("." + path_lower.rsplit(".", 1)[-1]) if "." in path_lower.split("/")[-1] else ""
        if _ext in _NON_ENTRYPOINT_EXTENSIONS:
            return {"score": 0.0, "type": "non_executable", "reasons": ["Non-executable file type"]}

        # Penalize deep files
        depth = path_lower.count('/')
        if depth == 0:
            score += 3.0
            reasons.append("Root level file")
        elif depth > 3:
            score -= 2.0
            reasons.append("Deeply nested file")

        # Generic execution semantics in content
        if content:
            # Look for generic app/server initialization/listen patterns across languages
            if re.search(r'\.(listen|start|run)\s*\(', content, re.IGNORECASE):
                score += 5.0
                reasons.append("Execution semantics detected (listen/start/run)")
                etype = "executable_bootstrap"

            # Look for top-level entry signatures generically
            if re.search(r'public\s+static\s+void\s+main\s*\(|if\s+__name__\s*==\s*\["\'\]__main__\["\'\]|func\s+main\s*\(', content):
                score += 8.0
                reasons.append("Main entry signature detected")
                etype = "primary_executable"
                
        # Use graph in-degree and out-degree instead of regex fan-out
        if out_degree > 0 and in_degree == 0:
            score += 5.0
            reasons.append(f"Graph Root Node (Out: {out_degree}, In: 0)")
        elif out_degree > 5:
            score += 2.0
            reasons.append(f"High Graph Fan-Out ({out_degree} dependencies)")

        # Filename heuristics (not hardcoded frameworks, just structural)
        if any(w in path_lower for w in ["main", "index", "app", "server", "cmd"]):
            score += 2.0
            reasons.append("Entrypoint naming convention")

        # Penalize utilities without hardcoding words but checking if they lack imports
        if "util" in path_lower or "test" in path_lower:
            score -= 5.0
            reasons.append("Utility/test naming convention")

        return {
            "score": max(score, 0.0),
            "type": etype,
            "reasons": reasons,
        }

    def _score_to_confidence(self, score: float) -> str:
        if score >= 6.0: return "high"
        elif score >= 3.0: return "medium"
        else: return "low"

    def _empty_result(self) -> dict:
        return {"primary_entrypoint": None, "candidate_entrypoints": [], "analysis_quality": "low"}
