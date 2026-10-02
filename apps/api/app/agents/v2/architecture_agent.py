"""
agents/v2/architecture_agent.py — Agent 2

Analyzes architecture using the ACTUAL dependency graph (DependencyEdge table).
Detects layers, circular dependencies, architectural violations, coupling issues.

EVIDENCE RULE: Every finding references real file paths + line numbers from DB edges.
Does NOT classify architecture from directory names alone.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

# Layer assignment from path segments (used ONLY as a starting point —
# actual layer violations require dependency evidence)
_LAYER_RANK: dict[str, int] = {
    "presentation": 5,   # routes, controllers, API handlers
    "business": 4,       # services, use cases
    "data": 3,           # repositories, DAO, ORM
    "model": 2,          # data models, schemas
    "infrastructure": 1, # config, middleware, auth
    "worker": 3,         # background tasks (same level as data)
    "utility": 0,        # shared utils (lowest, can be imported by all)
    "test": -1,          # tests (outside the hierarchy)
}

_LAYER_KEYWORDS: list[tuple[str, list[str]]] = [
    ("presentation",  ["route", "router", "controller", "handler", "endpoint", "view", "api"]),
    ("business",      ["service", "usecase", "use_case", "business", "logic", "manager", "domain"]),
    ("data",          ["repo", "repository", "dao", "store", "crud", "db", "database", "query", "orm"]),
    ("model",         ["model", "schema", "entity", "entities", "dto", "types"]),
    ("infrastructure",["config", "settings", "env", "middleware", "auth", "security", "constants"]),
    ("worker",        ["worker", "task", "job", "queue", "celery", "background", "scheduler"]),
    ("utility",       ["util", "utils", "helper", "helpers", "common", "shared", "lib"]),
    ("test",          ["test", "tests", "spec", "specs", "__test__"]),
]


def _classify_layer(path: str) -> str:
    p = path.lower().replace("\\", "/")
    parts = p.split("/")
    basename = parts[-1].rsplit(".", 1)[0] if "." in parts[-1] else parts[-1]
    for layer, keywords in _LAYER_KEYWORDS:
        for part in parts + [basename]:
            for kw in keywords:
                if kw == part or kw in part:
                    return layer
    return "other"


def _detect_cycles(adj: dict[str, set[str]]) -> list[list[str]]:
    """DFS cycle detection — returns list of cycles (each a path of file paths)."""
    visited: set[str] = set()
    rec_stack: set[str] = set()
    cycles: list[list[str]] = []

    def dfs(node: str, path: list[str]) -> None:
        visited.add(node)
        rec_stack.add(node)
        for neighbor in adj.get(node, set()):
            if neighbor not in visited:
                dfs(neighbor, path + [neighbor])
            elif neighbor in rec_stack:
                # Found a cycle — extract the cycle portion
                idx = path.index(neighbor) if neighbor in path else 0
                cycle = path[idx:] + [neighbor]
                if len(cycle) >= 2:
                    cycles.append(cycle[:6])  # cap cycle length for readability
        rec_stack.discard(node)

    for node in list(adj.keys()):
        if node not in visited:
            dfs(node, [node])

    # Deduplicate cycles (normalize by sorting)
    seen: set[str] = set()
    unique: list[list[str]] = []
    for c in cycles:
        key = "->".join(sorted(c))
        if key not in seen:
            seen.add(key)
            unique.append(c)
    return unique[:10]  # limit to 10 most important cycles


class ArchitectureAgentV2:
    """
    Agent 2 — Architecture Analyzer.
    Uses real DependencyEdge data to detect violations, cycles, coupling.
    """

    AGENT_NAME = "architecture"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"ArchitectureAgentV2 failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        # ── Load files ────────────────────────────────────────────────────────
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()
        file_map: dict[str, File] = {f.id: f for f in files}
        path_map: dict[str, File] = {f.path: f for f in files}

        # ── Load dependency edges ──────────────────────────────────────────────
        edges = db.execute(
            select(DependencyEdge).where(DependencyEdge.repository_id == repo_id)
        ).scalars().all()

        if not files:
            return {"status": "completed", "agent": self.AGENT_NAME,
                    "findings": [], "layers": [], "note": "No files indexed"}

        # ── Layer classification ────────────────────────────────────────────────
        layer_map: dict[str, str] = {}  # file_id -> layer
        path_layer: dict[str, str] = {}  # path -> layer
        for f in files:
            layer = _classify_layer(f.path)
            layer_map[f.id] = layer
            path_layer[f.path] = layer

        layer_counts: dict[str, int] = defaultdict(int)
        layer_files: dict[str, list[str]] = defaultdict(list)
        for f in files:
            l = layer_map.get(f.id, "other")
            layer_counts[l] += 1
            layer_files[l].append(f.path)

        layers = [
            {
                "name": l,
                "file_count": c,
                "example_files": layer_files[l][:3],
            }
            for l, c in sorted(layer_counts.items(), key=lambda x: -x[1])
            if l != "other" and c > 0
        ]

        # ── Build adjacency list (for cycle detection) ─────────────────────────
        adj: dict[str, set[str]] = defaultdict(set)
        fan_in: dict[str, int] = defaultdict(int)
        fan_out: dict[str, int] = defaultdict(int)

        edge_details: list[tuple[str, str, DependencyEdge]] = []  # (src_path, tgt_path, edge)

        for edge in edges:
            src = file_map.get(edge.source_file_id or "")
            tgt = file_map.get(edge.target_file_id or "")
            if not src or not tgt:
                continue
            src_path = src.path
            tgt_path = tgt.path
            adj[src_path].add(tgt_path)
            fan_out[src_path] += 1
            fan_in[tgt_path] += 1
            edge_details.append((src_path, tgt_path, edge))

        # ── Cycle Detection ──────────────────────────────────────────────────
        cycles = _detect_cycles(adj)

        # ── Findings (LLM Synthesis) ─────────────────────────────────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        # Serialize the context for the LLM
        data_context = "Architecture Context:\n"
        data_context += f"Layers: {layer_counts}\n"
        
        data_context += "Edge Connections (Sample):\n"
        for src_path, tgt_path, _ in edge_details[:100]:
             data_context += f"  {src_path} imports {tgt_path}\n"
             
        data_context += f"Cycles detected: {cycles[:5]}\n"
        
        data_context += "High fan-out (Coupling):\n"
        for path, count in sorted(fan_out.items(), key=lambda x: -x[1])[:10]:
             data_context += f"  {path}: {count} outbound\n"
             
        data_context += "High fan-in (Hubs):\n"
        for path, count in sorted(fan_in.items(), key=lambda x: -x[1])[:10]:
             data_context += f"  {path}: {count} inbound\n"
             
        system_prompt = (
            "You are an expert software architect analyzing a codebase's dependency graph. "
            "Identify architectural violations, tight coupling, circular dependencies, and hub files. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        findings = ask_llm_for_findings(self.AGENT_NAME, system_prompt, data_context, repo_id)

        severity_counts = count_by_severity(findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in findings],
            "findings_count": len(findings),
            "severity_counts": severity_counts,
            "layers": layers,
            "total_edges": len(edges),
            "cycles_found": len(cycles),
            "high_fan_out_files": [
                {"path": p, "fan_out": c}
                for p, c in sorted(fan_out.items(), key=lambda x: -x[1])[:10]
            ],
            "high_fan_in_files": [
                {"path": p, "fan_in": c}
                for p, c in sorted(fan_in.items(), key=lambda x: -x[1])[:10]
            ],
        }
