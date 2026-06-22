"""
intelligence.py — Predictive and Decision-Intelligent endpoints.

POST /repos/{id}/simulate           — What-if simulation engine
GET  /repos/{id}/action-priority    — Action prioritization engine
POST /repos/{id}/risk-forecast      — Risk impact forecast for file changes
GET  /repos/{id}/confidence-stability — Confidence stability metric
"""
from __future__ import annotations

import json
import logging
import math
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.db.models.repository import Repository
from app.utils.time import utc_now

logger = logging.getLogger(__name__)
router = APIRouter(tags=["intelligence"])

# ---------------------------------------------------------------------------
# Shared scoring constants (mirrors self_heal.py thresholds)
# ---------------------------------------------------------------------------

_GRAPH_DENSITY_SPARSE = 0.15
_FLOW_CONF_HIGH       = 0.70
_FLOW_CONF_LOW        = 0.40
_TEST_RATIO_GOOD      = 0.20
_TEST_RATIO_LOW       = 0.05


# ---------------------------------------------------------------------------
# Helpers — read current signals from DB
# ---------------------------------------------------------------------------

def _read_signals(repo_id: str, db: Session) -> dict:
    """Read current health signals for a repo. Never raises."""
    try:
        repo = db.get(Repository, repo_id)
        if not repo:
            return {}

        file_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0

        chunk_count = db.scalar(
            select(func.count(EmbeddingChunk.id)).where(
                EmbeddingChunk.repository_id == repo_id
            )
        ) or 0

        edge_count = db.scalar(
            select(func.count(DependencyEdge.id)).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ) or 0

        test_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_test.is_(True),
            )
        ) or 0

        source_count = db.scalar(
            select(func.count(File.id)).where(
                File.repository_id == repo_id,
                File.is_test.is_(False),
                File.is_generated.is_(False),
                File.is_vendor.is_(False),
            )
        ) or 0

        test_ratio = test_count / max(test_count + source_count, 1)
        graph_density = edge_count / max(file_count, 1)
        embed_ratio = chunk_count / max(file_count, 1)

        # Flow confidence from latest agent result
        flow_confidence = 0.0
        flow_basis = "unknown"
        try:
            from app.db.models.agent_result import AgentResult
            agent_row = db.query(AgentResult).filter(
                AgentResult.repository_id == repo_id,
                AgentResult.status == "completed",
            ).first()
            if agent_row and agent_row.result_json:
                agent_data = json.loads(agent_row.result_json)
                flow_agent = (
                    agent_data.get("refined_agents", {}).get("flow") or
                    agent_data.get("agents", {}).get("flow", {})
                )
                flow_confidence = float(flow_agent.get("confidence", 0.0) or 0.0)
                flow_basis = flow_agent.get("confidence_basis", "unknown")
        except Exception:
            pass

        return {
            "status": repo.status or "unknown",
            "failure_type": repo.failure_type,
            "file_count": file_count,
            "chunk_count": chunk_count,
            "edge_count": edge_count,
            "test_count": test_count,
            "source_count": source_count,
            "test_ratio": round(test_ratio, 3),
            "graph_density": round(graph_density, 3),
            "embed_ratio": round(embed_ratio, 3),
            "flow_confidence": round(flow_confidence, 2),
            "flow_basis": flow_basis,
        }
    except Exception as e:
        logger.warning(f"_read_signals failed for {repo_id}: {e}")
        return {}


def _score_from_signals(signals: dict) -> tuple[int, list[dict]]:
    """
    Compute health score from signals dict.
    Returns (score, factors[]).
    Mirrors _compute_system_health logic exactly.
    """
    score = 100
    factors: list[dict] = []

    def _deduct(name: str, impact: int, reason: str) -> None:
        nonlocal score
        score += impact
        factors.append({"name": name, "impact": impact, "reason": reason})

    status = signals.get("status", "unknown")
    file_count = signals.get("file_count", 0)
    chunk_count = signals.get("chunk_count", 0)
    edge_count = signals.get("edge_count", 0)
    test_ratio = signals.get("test_ratio", 0.0)
    graph_density = signals.get("graph_density", 0.0)
    embed_ratio = signals.get("embed_ratio", 0.0)
    flow_confidence = signals.get("flow_confidence", 0.0)
    flow_basis = signals.get("flow_basis", "unknown")
    source_count = signals.get("source_count", 0)

    if status == "failed":
        _deduct("indexing_failed", -40, "Repository indexing failed")
    elif status == "indexed":
        _deduct("embeddings_missing", -15, "Files indexed but embeddings not generated")

    if file_count == 0 and status not in ("pending", "indexing", "retrying"):
        _deduct("no_files", -20, "No files indexed")

    if file_count > 0 and chunk_count == 0:
        _deduct("no_embeddings", -15, "Embedding step did not execute")
    elif file_count > 0 and embed_ratio < 0.3:
        _deduct("low_embedding_coverage", -8, f"Low embedding coverage ({int(embed_ratio*100)}%)")

    if file_count > 5 and edge_count == 0:
        _deduct("graph_empty", -20, "Dependency graph is empty")
    elif file_count > 5 and edge_count < 5:
        _deduct("graph_too_sparse", -15, f"Only {edge_count} edges for {file_count} files")
    elif graph_density < _GRAPH_DENSITY_SPARSE and file_count > 5:
        _deduct("graph_sparse", -8, f"Graph density {int(graph_density*100)}% < 15%")

    if flow_basis in ("import", "inferred", "no_edges") and file_count > 0:
        _deduct("flow_basis_import", -8, f"Flow derived from {flow_basis} only")
    elif flow_confidence < _FLOW_CONF_LOW and file_count > 0:
        _deduct("flow_low_confidence", -10, f"Flow confidence {int(flow_confidence*100)}% < 40%")
    elif flow_confidence < _FLOW_CONF_HIGH and file_count > 0:
        _deduct("flow_partial_confidence", -4, f"Flow confidence {int(flow_confidence*100)}% < 70%")

    if test_ratio < 0.01 and source_count > 5:
        _deduct("test_coverage_zero", -15, "Zero test files")
    elif test_ratio < _TEST_RATIO_LOW and source_count > 10:
        _deduct("test_coverage_very_low", -8, f"Test coverage {int(test_ratio*100)}% < 5%")
    elif test_ratio < _TEST_RATIO_GOOD and source_count > 10:
        _deduct("test_coverage_low", -4, f"Test coverage {int(test_ratio*100)}% < 20%")

    return max(0, min(100, score)), factors



# ---------------------------------------------------------------------------
# Part 1 — What-If Simulation Engine
# ---------------------------------------------------------------------------

class HypotheticalChange(BaseModel):
    type: str   # increase_test_coverage | increase_graph_density | fix_embeddings |
                # improve_flow_confidence | fix_indexing
    value: Optional[float] = None  # target value (e.g. 0.6 = 60%)


class SimulateRequest(BaseModel):
    hypothetical_changes: List[HypotheticalChange]


@router.post("/repos/{repo_id}/simulate")
def simulate_changes(
    repo_id: str,
    payload: SimulateRequest,
    db: Session = Depends(get_db),
):
    """
    What-if simulation engine.

    Given a list of hypothetical improvements, compute the projected health score
    and show exactly how much each change contributes.

    Example:
      POST /repos/{id}/simulate
      {"hypothetical_changes": [
        {"type": "increase_test_coverage", "value": 0.6},
        {"type": "increase_graph_density", "value": 0.4}
      ]}
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    signals = _read_signals(repo_id, db)
    if not signals:
        raise HTTPException(status_code=503, detail="Could not read repository signals")

    current_score, current_factors = _score_from_signals(signals)

    # Apply hypothetical changes to signals
    projected_signals = dict(signals)
    change_descriptions: list[str] = []

    for change in payload.hypothetical_changes:
        t = change.type
        v = change.value

        if t == "increase_test_coverage" and v is not None:
            projected_signals["test_ratio"] = min(1.0, float(v))
            projected_signals["test_count"] = max(1, int(signals.get("source_count", 10) * v))
            change_descriptions.append(f"Test coverage → {int(v*100)}%")

        elif t == "increase_graph_density" and v is not None:
            projected_signals["graph_density"] = min(2.0, float(v))
            projected_signals["edge_count"] = max(1, int(signals.get("file_count", 10) * v))
            change_descriptions.append(f"Graph density → {int(v*100)}%")

        elif t == "fix_embeddings":
            projected_signals["chunk_count"] = max(1, signals.get("file_count", 10))
            projected_signals["embed_ratio"] = 1.0
            change_descriptions.append("Embeddings generated for all files")

        elif t == "improve_flow_confidence" and v is not None:
            projected_signals["flow_confidence"] = min(1.0, float(v))
            if v >= 0.7:
                projected_signals["flow_basis"] = "call_graph"
            elif v >= 0.5:
                projected_signals["flow_basis"] = "semantic"
            change_descriptions.append(f"Flow confidence → {int(v*100)}%")

        elif t == "fix_indexing":
            projected_signals["status"] = "ready"
            projected_signals["failure_type"] = None
            change_descriptions.append("Indexing fixed — repository fully indexed")

        elif t == "add_tests" and v is not None:
            # v = number of test files to add
            current_tests = signals.get("test_count", 0)
            current_source = signals.get("source_count", 10)
            new_tests = current_tests + int(v)
            projected_signals["test_count"] = new_tests
            projected_signals["test_ratio"] = new_tests / max(new_tests + current_source, 1)
            change_descriptions.append(f"Add {int(v)} test files")

    projected_score, projected_factors = _score_from_signals(projected_signals)
    delta = projected_score - current_score

    # Compute per-change impact by diffing factor lists
    current_factor_map = {f["name"]: f["impact"] for f in current_factors}
    projected_factor_map = {f["name"]: f["impact"] for f in projected_factors}

    # Find factors that changed
    all_factor_names = set(current_factor_map) | set(projected_factor_map)
    factor_deltas: list[dict] = []
    for name in all_factor_names:
        old_impact = current_factor_map.get(name, 0)
        new_impact = projected_factor_map.get(name, 0)
        diff = new_impact - old_impact  # positive = improvement (less deduction)
        if diff != 0:
            factor_deltas.append({
                "name": name,
                "impact": diff,  # positive = score gain
                "old_deduction": old_impact,
                "new_deduction": new_impact,
                "reason": f"{name.replace('_', ' ')} improved",
            })

    factor_deltas.sort(key=lambda f: -f["impact"])

    # Build human-readable projection message
    if delta > 0:
        projection_message = (
            f"If {' and '.join(change_descriptions)}, "
            f"system health improves from {current_score}% → {projected_score}% (+{delta})"
        )
    elif delta < 0:
        projection_message = (
            f"These changes would reduce health from {current_score}% → {projected_score}% ({delta})"
        )
    else:
        projection_message = (
            f"These changes would not significantly affect health score ({current_score}%)"
        )

    return {
        "repo_id": repo_id,
        "current_score": current_score,
        "projected_score": projected_score,
        "delta": delta,
        "changes_applied": change_descriptions,
        "factors": factor_deltas,
        "projection_message": projection_message,
        "current_signals": {
            "test_ratio": signals.get("test_ratio", 0),
            "graph_density": signals.get("graph_density", 0),
            "flow_confidence": signals.get("flow_confidence", 0),
            "embed_ratio": signals.get("embed_ratio", 0),
        },
        "projected_signals": {
            "test_ratio": projected_signals.get("test_ratio", 0),
            "graph_density": projected_signals.get("graph_density", 0),
            "flow_confidence": projected_signals.get("flow_confidence", 0),
            "embed_ratio": projected_signals.get("embed_ratio", 0),
        },
        "computed_at": utc_now().isoformat(),
    }


# ---------------------------------------------------------------------------
# Part 2 — Action Prioritization Engine
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/action-priority")
def get_action_priority(repo_id: str, db: Session = Depends(get_db)):
    """
    Action prioritization engine.

    Computes the score gain for each possible improvement action and ranks them.
    Returns: "Recommended action: Add tests (highest score gain +18)"
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    signals = _read_signals(repo_id, db)
    if not signals:
        raise HTTPException(status_code=503, detail="Could not read repository signals")

    current_score, _ = _score_from_signals(signals)

    # Simulate each possible action and compute its score gain
    actions: list[dict] = []

    # Action 1: Add tests to reach 20% coverage
    if signals.get("test_ratio", 0) < _TEST_RATIO_GOOD:
        sim = dict(signals)
        sim["test_ratio"] = _TEST_RATIO_GOOD
        sim["test_count"] = max(1, int(signals.get("source_count", 10) * _TEST_RATIO_GOOD))
        projected, _ = _score_from_signals(sim)
        gain = projected - current_score
        if gain > 0:
            actions.append({
                "action": "add_tests",
                "label": "Add test coverage",
                "description": f"Increase test coverage to {int(_TEST_RATIO_GOOD*100)}%",
                "score_gain": gain,
                "projected_score": projected,
                "effort": "high",
                "rationale": (
                    f"Current test coverage is {int(signals.get('test_ratio',0)*100)}%. "
                    f"Reaching {int(_TEST_RATIO_GOOD*100)}% would add +{gain} to health score."
                ),
            })

    # Action 2: Fix embeddings
    if signals.get("chunk_count", 0) == 0 and signals.get("file_count", 0) > 0:
        sim = dict(signals)
        sim["chunk_count"] = signals.get("file_count", 10)
        sim["embed_ratio"] = 1.0
        projected, _ = _score_from_signals(sim)
        gain = projected - current_score
        if gain > 0:
            actions.append({
                "action": "fix_embeddings",
                "label": "Generate embeddings",
                "description": "Run embedding step to enable semantic search",
                "score_gain": gain,
                "projected_score": projected,
                "effort": "low",
                "rationale": (
                    "Embeddings are missing. Running the embed step would unlock "
                    f"Ask Repo and semantic search, adding +{gain} to health score."
                ),
            })

    # Action 3: Rebuild graph (improve density to 0.3)
    if signals.get("graph_density", 0) < _GRAPH_DENSITY_SPARSE:
        sim = dict(signals)
        sim["graph_density"] = 0.30
        sim["edge_count"] = max(1, int(signals.get("file_count", 10) * 0.30))
        projected, _ = _score_from_signals(sim)
        gain = projected - current_score
        if gain > 0:
            actions.append({
                "action": "rebuild_graph",
                "label": "Rebuild dependency graph",
                "description": "Re-parse to improve graph density to 30%",
                "score_gain": gain,
                "projected_score": projected,
                "effort": "medium",
                "rationale": (
                    f"Graph density is {int(signals.get('graph_density',0)*100)}%. "
                    f"Re-parsing to reach 30% density would add +{gain} to health score."
                ),
            })

    # Action 4: Improve flow confidence
    if signals.get("flow_confidence", 0) < _FLOW_CONF_HIGH:
        sim = dict(signals)
        sim["flow_confidence"] = _FLOW_CONF_HIGH
        sim["flow_basis"] = "semantic"
        projected, _ = _score_from_signals(sim)
        gain = projected - current_score
        if gain > 0:
            actions.append({
                "action": "improve_flow",
                "label": "Improve flow analysis",
                "description": "Re-index to improve execution flow confidence",
                "score_gain": gain,
                "projected_score": projected,
                "effort": "medium",
                "rationale": (
                    f"Flow confidence is {int(signals.get('flow_confidence',0)*100)}%. "
                    f"Re-indexing with better symbol extraction would add +{gain} to health score."
                ),
            })

    # Action 5: Full re-index (if failed)
    if signals.get("status") == "failed" or signals.get("file_count", 0) == 0:
        sim = dict(signals)
        sim["status"] = "ready"
        sim["failure_type"] = None
        sim["file_count"] = max(signals.get("file_count", 0), 10)
        projected, _ = _score_from_signals(sim)
        gain = projected - current_score
        if gain > 0:
            actions.append({
                "action": "full_reindex",
                "label": "Full re-index",
                "description": "Re-clone, re-parse, and re-embed the repository",
                "score_gain": gain,
                "projected_score": projected,
                "effort": "high",
                "rationale": (
                    "Repository indexing failed or has no files. "
                    f"A full re-index would add +{gain} to health score."
                ),
            })

    # Sort by score gain descending
    actions.sort(key=lambda a: -a["score_gain"])

    # Build recommendation
    if actions:
        top = actions[0]
        recommendation = (
            f"Recommended action: {top['label']} "
            f"(highest score gain +{top['score_gain']}, "
            f"effort: {top['effort']})"
        )
    else:
        recommendation = "System is already well-optimized. No high-impact actions identified."

    return {
        "repo_id": repo_id,
        "current_score": current_score,
        "actions": actions,
        "top_recommendation": recommendation,
        "computed_at": utc_now().isoformat(),
    }



# ---------------------------------------------------------------------------
# Part 3 — Risk Impact Forecast
# ---------------------------------------------------------------------------

class RiskForecastRequest(BaseModel):
    changed_files: List[str]


@router.post("/repos/{repo_id}/risk-forecast")
def risk_forecast(
    repo_id: str,
    payload: RiskForecastRequest,
    db: Session = Depends(get_db),
):
    """
    Risk impact forecast for file changes.

    Given a list of files that will change, predict:
    - Which execution paths are affected
    - How many files depend on the changed files
    - Risk increase estimate
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    if not payload.changed_files:
        raise HTTPException(status_code=400, detail="changed_files cannot be empty")

    try:
        # Resolve file paths to IDs
        file_rows = list(db.execute(
            select(File.id, File.path, File.language, File.file_kind)
            .where(File.repository_id == repo_id)
        ).all())

        path_to_id = {row[1]: row[0] for row in file_rows}
        id_to_path = {row[0]: row[1] for row in file_rows}

        # Match changed files (exact + suffix match)
        changed_ids: set[str] = set()
        unresolved: list[str] = []
        for cf in payload.changed_files:
            fid = path_to_id.get(cf)
            if not fid:
                # Try suffix match
                for path, pid in path_to_id.items():
                    if path.endswith("/" + cf) or path == cf:
                        fid = pid
                        break
            if fid:
                changed_ids.add(fid)
            else:
                unresolved.append(cf)

        if not changed_ids:
            return {
                "repo_id": repo_id,
                "changed_files": payload.changed_files,
                "unresolved_files": unresolved,
                "affected_files": [],
                "affected_paths_count": 0,
                "risk_increase": 0,
                "forecast_message": (
                    f"None of the specified files were found in the indexed repository. "
                    f"Unresolved: {', '.join(unresolved[:3])}"
                ),
                "computed_at": utc_now().isoformat(),
            }

        # Load all edges
        edge_rows = list(db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id, DependencyEdge.edge_type)
            .where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ).all())

        # Build reverse adjacency (who depends on each file)
        reverse_adj: dict[str, list[str]] = {}
        for src, tgt, etype in edge_rows:
            if tgt not in reverse_adj:
                reverse_adj[tgt] = []
            reverse_adj[tgt].append(src)

        # BFS: find all files that depend on changed files (up to depth 3)
        affected: dict[str, dict] = {}  # file_id -> {depth, edge_types}
        queue = [(fid, 0) for fid in changed_ids]
        visited = set(changed_ids)

        while queue:
            fid, depth = queue.pop(0)
            if depth >= 3:
                continue
            for dep_fid in reverse_adj.get(fid, []):
                if dep_fid not in visited:
                    visited.add(dep_fid)
                    affected[dep_fid] = {"depth": depth + 1}
                    queue.append((dep_fid, depth + 1))

        # Also find outgoing dependencies (what changed files depend on)
        forward_adj: dict[str, list[str]] = {}
        for src, tgt, etype in edge_rows:
            if src not in forward_adj:
                forward_adj[src] = []
            forward_adj[src].append(tgt)

        downstream: set[str] = set()
        for fid in changed_ids:
            for dep in forward_adj.get(fid, []):
                if dep not in changed_ids:
                    downstream.add(dep)

        # Load risk scores for affected files
        risk_map: dict[str, float] = {}
        try:
            from app.services.risk_service import RiskService
            rs = RiskService(db)
            for item in rs.get_hotspots(repo_id, limit=1000):
                risk_map[item["file_id"]] = item["risk_score"]
        except Exception:
            pass

        # Build affected file list
        affected_files = []
        for fid, info in sorted(affected.items(), key=lambda x: x[1]["depth"]):
            path = id_to_path.get(fid, fid)
            risk_score = risk_map.get(fid, 0.0)
            affected_files.append({
                "file_id": fid,
                "path": path,
                "name": path.split("/")[-1],
                "dependency_depth": info["depth"],
                "risk_score": round(risk_score, 1),
                "risk_level": "high" if risk_score >= 60 else "medium" if risk_score >= 30 else "low",
            })

        affected_files.sort(key=lambda f: (-f["risk_score"], f["dependency_depth"]))

        # Compute risk increase estimate
        changed_risk = sum(risk_map.get(fid, 20.0) for fid in changed_ids)
        affected_high_risk = sum(1 for f in affected_files if f["risk_level"] == "high")
        risk_increase = min(50, int(changed_risk / max(len(changed_ids), 1) * 0.3 + affected_high_risk * 5))

        # Check flow paths
        flow_paths_affected = 0
        try:
            from app.db.models.agent_result import AgentResult
            agent_row = db.query(AgentResult).filter(
                AgentResult.repository_id == repo_id,
                AgentResult.status == "completed",
            ).first()
            if agent_row and agent_row.result_json:
                agent_data = json.loads(agent_row.result_json)
                flow_agent = (
                    agent_data.get("refined_agents", {}).get("flow") or
                    agent_data.get("agents", {}).get("flow", {})
                )
                for wf in flow_agent.get("workflows", []):
                    for step in wf.get("steps", []):
                        step_path = step.get("path", "")
                        if any(step_path.endswith(cf) or cf.endswith(step_path.split("/")[-1])
                               for cf in payload.changed_files):
                            flow_paths_affected += 1
                            break
        except Exception:
            pass

        # Build forecast message
        changed_names = [id_to_path.get(fid, fid).split("/")[-1] for fid in changed_ids]
        if affected_files:
            forecast_message = (
                f"Changing {', '.join(changed_names[:2])} affects "
                f"{len(affected_files)} dependent file(s) "
                f"and {flow_paths_affected} execution path(s). "
                f"Estimated risk increase: +{risk_increase}."
            )
        else:
            forecast_message = (
                f"Changing {', '.join(changed_names[:2])} has no detected downstream dependencies. "
                "Impact appears isolated."
            )

        return {
            "repo_id": repo_id,
            "changed_files": payload.changed_files,
            "resolved_changed_files": [id_to_path.get(fid, fid) for fid in changed_ids],
            "unresolved_files": unresolved,
            "affected_files": affected_files[:20],
            "affected_count": len(affected_files),
            "downstream_dependencies": len(downstream),
            "flow_paths_affected": flow_paths_affected,
            "risk_increase": risk_increase,
            "forecast_message": forecast_message,
            "computed_at": utc_now().isoformat(),
        }

    except Exception as e:
        logger.error(f"risk_forecast failed for {repo_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Forecast failed: {e}")


# ---------------------------------------------------------------------------
# Part 4 — Confidence Stability Metric
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/confidence-stability")
def get_confidence_stability(repo_id: str, db: Session = Depends(get_db)):
    """
    Confidence stability metric.

    Reads all stored agent results for this repo and computes variance
    in health score over time.

    Returns: "Confidence unstable — fluctuates ±15% across runs"
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    try:
        from app.db.models.agent_result import AgentResult

        # Get all completed results (upsert means only 1 row, but we track history in result_json)
        rows = db.query(AgentResult).filter(
            AgentResult.repository_id == repo_id,
        ).all()

        scores: list[dict] = []
        for row in rows:
            if row.result_json:
                try:
                    data = json.loads(row.result_json)
                    score = data.get("coordinator", {}).get("health_score")
                    if score is not None:
                        scores.append({
                            "score": score,
                            "generated_at": row.generated_at.isoformat() if row.generated_at else None,
                        })
                except Exception:
                    pass

        # Also read evolution history from the stored result
        if rows and rows[0].result_json:
            try:
                data = json.loads(rows[0].result_json)
                evolution = data.get("confidence_evolution", {})
                if evolution.get("has_previous") and evolution.get("previous_score") is not None:
                    scores.append({
                        "score": evolution["previous_score"],
                        "generated_at": evolution.get("previous_run_at"),
                    })
            except Exception:
                pass

        if len(scores) < 2:
            current_score, _ = _score_from_signals(_read_signals(repo_id, db))
            return {
                "repo_id": repo_id,
                "score_history": [{"score": current_score, "generated_at": utc_now().isoformat()}],
                "variance": 0,
                "std_dev": 0,
                "min_score": current_score,
                "max_score": current_score,
                "range": 0,
                "stability_label": "stable",
                "stability_message": "Only one data point — run agents multiple times to track stability.",
                "computed_at": utc_now().isoformat(),
            }

        score_values = [s["score"] for s in scores]
        mean = sum(score_values) / len(score_values)
        variance = sum((s - mean) ** 2 for s in score_values) / len(score_values)
        std_dev = math.sqrt(variance)
        score_range = max(score_values) - min(score_values)

        if score_range >= 20:
            stability_label = "unstable"
            stability_message = f"Confidence unstable — fluctuates ±{int(score_range/2)}% across runs."
        elif score_range >= 10:
            stability_label = "variable"
            stability_message = f"Confidence variable — fluctuates ±{int(score_range/2)}% across runs."
        else:
            stability_label = "stable"
            stability_message = f"Confidence stable — consistent within ±{int(score_range/2)}% across runs."

        return {
            "repo_id": repo_id,
            "score_history": scores,
            "mean_score": round(mean, 1),
            "variance": round(variance, 2),
            "std_dev": round(std_dev, 2),
            "min_score": min(score_values),
            "max_score": max(score_values),
            "range": score_range,
            "stability_label": stability_label,
            "stability_message": stability_message,
            "computed_at": utc_now().isoformat(),
        }

    except Exception as e:
        logger.error(f"Confidence stability failed for {repo_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Stability check failed: {e}")


# ---------------------------------------------------------------------------
# Part 5 — Symbol & File Intelligence
# ---------------------------------------------------------------------------

@router.get("/repos/{repo_id}/intelligence/symbols/{symbol_name}")
def get_symbol_intelligence(
    repo_id: str,
    symbol_name: str,
    db: Session = Depends(get_db),
):
    """
    Get deep, structured intelligence for a specific symbol via LLM generation.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.symbol_intelligence_service import SymbolIntelligenceService
    service = SymbolIntelligenceService(db)
    return service.get_symbol_intelligence(repo_id, symbol_name)


@router.get("/repos/{repo_id}/intelligence/files")
def get_file_intelligence(
    repo_id: str,
    path: str,
    db: Session = Depends(get_db),
):
    """
    Get structured intelligence for a file via LLM generation.
    """
    repo = db.get(Repository, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")

    from app.services.symbol_intelligence_service import SymbolIntelligenceService
    service = SymbolIntelligenceService(db)
    return service.get_file_intelligence(repo_id, path)
