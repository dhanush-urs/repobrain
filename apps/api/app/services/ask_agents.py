"""
ask_agents.py — Multi-agent reasoning layer for Ask Repo.

Agents (all deterministic, no LLM):
  FlowAgent   — graph-based execution path reasoning
  CodeAgent   — RAG-based code retrieval and grounding
  RiskAgent   — impact-based risk assessment

Coordinator  — merges outputs with confidence weighting (LLM optional)

Design:
  - Each agent returns: answer, confidence, evidence, limitations
  - Coordinator runs debate: challenges low-confidence reasoning
  - Final response: structured with agent insights + limitations
  - Graph reasoning prioritized over import-based flow
  - No hallucination: if context missing → explicit "not found"
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from typing import Generator

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.symbol import Symbol

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Grounding validation guard
# ---------------------------------------------------------------------------

_SCORE_THRESHOLD = 0.35  # minimum top-chunk score to allow answer generation


def validate_answer(chunks: list[dict], scores: list[float]) -> bool:
    """
    Grounding guard: only allow answer generation if context is sufficient.

    Rules:
    - chunks must be non-empty
    - max score must be >= SCORE_THRESHOLD (0.35)
    - at least one chunk must have non-empty content

    Returns True if answer generation is allowed.
    """
    if not chunks:
        return False
    if not scores or max(scores) < _SCORE_THRESHOLD:
        return False
    if not any((c.get("snippet") or c.get("content") or "").strip() for c in chunks):
        return False
    return True

# ---------------------------------------------------------------------------
# Agent result type
# ---------------------------------------------------------------------------

class AgentResult:
    """Structured result from a single agent."""
    def __init__(
        self,
        agent: str,
        answer: str,
        confidence: float,          # 0.0 – 1.0
        confidence_basis: str,      # "call_graph" | "import" | "rag" | "risk" | "none"
        evidence: list[dict],       # retrieved chunks / graph nodes
        limitations: list[str],
        reasoning_steps: list[str], # how the agent arrived at the answer
    ):
        self.agent = agent
        self.answer = answer
        self.confidence = confidence
        self.confidence_basis = confidence_basis
        self.evidence = evidence
        self.limitations = limitations
        self.reasoning_steps = reasoning_steps

    def to_dict(self) -> dict:
        return {
            "agent": self.agent,
            "answer": self.answer,
            "confidence": round(self.confidence, 2),
            "confidence_basis": self.confidence_basis,
            "evidence_count": len(self.evidence),
            "limitations": self.limitations,
            "reasoning_steps": self.reasoning_steps,
        }


# ---------------------------------------------------------------------------
# Flow Agent — graph-based execution path reasoning
# ---------------------------------------------------------------------------

class FlowAgent:
    """
    Answers questions about execution flow using the call graph.
    Prioritizes call edges over import edges.
    Never hallucinates — returns explicit "not found" when graph is sparse.
    """

    # Edge types ordered by reliability (call > semantic > import > inferred)
    _CALL_TYPES = frozenset({"call", "event_trigger", "gui_navigation", "gui_action"})
    _SEMANTIC_TYPES = frozenset({"route_to_service", "service_to_model", "uses_symbol", "inferred_api"})
    _IMPORT_TYPES = frozenset({"import", "from_import", "require", "export"})
    _INFERRED_TYPES = frozenset({"inferred", "inferred_naming"})

    def run(self, repo_id: str, question: str, db: Session) -> AgentResult:
        try:
            return self._analyze(repo_id, question, db)
        except Exception as e:
            logger.warning(f"FlowAgent failed: {e}")
            return AgentResult(
                agent="flow",
                answer="Not found in repository context",
                confidence=0.0,
                confidence_basis="none",
                evidence=[],
                limitations=[f"Flow agent error: {e}"],
                reasoning_steps=[],
            )

    def _analyze(self, repo_id: str, question: str, db: Session) -> AgentResult:
        reasoning: list[str] = []

        # Load all edges for this repo
        edge_rows = list(db.execute(
            select(
                DependencyEdge.source_file_id,
                DependencyEdge.target_file_id,
                DependencyEdge.edge_type,
                DependencyEdge.source_ref,
                DependencyEdge.target_ref,
            ).where(
                DependencyEdge.repository_id == repo_id,
                DependencyEdge.source_file_id.isnot(None),
                DependencyEdge.target_file_id.isnot(None),
            )
        ).all())

        if not edge_rows:
            return AgentResult(
                agent="flow",
                answer="Not found in repository context",
                confidence=0.0,
                confidence_basis="none",
                evidence=[],
                limitations=["Dependency graph is empty — re-index to build call graph."],
                reasoning_steps=["No edges found in dependency graph."],
            )

        # Count edge types to determine graph quality
        call_count = sum(1 for _, _, et, _, _ in edge_rows if et in self._CALL_TYPES)
        semantic_count = sum(1 for _, _, et, _, _ in edge_rows if et in self._SEMANTIC_TYPES)
        import_count = sum(1 for _, _, et, _, _ in edge_rows if et in self._IMPORT_TYPES)
        inferred_count = sum(1 for _, _, et, _, _ in edge_rows if et in self._INFERRED_TYPES)
        total = len(edge_rows)

        reasoning.append(f"Graph has {total} edges: {call_count} call, {semantic_count} semantic, {import_count} import, {inferred_count} inferred.")

        # Determine confidence basis (prioritize call > semantic > import > inferred)
        if call_count / max(total, 1) >= 0.3:
            confidence_basis = "call_graph"
            base_confidence = 0.80
        elif (call_count + semantic_count) / max(total, 1) >= 0.2:
            confidence_basis = "semantic"
            base_confidence = 0.60
        elif import_count / max(total, 1) >= 0.5:
            confidence_basis = "import"
            base_confidence = 0.35  # import-only is LOW confidence for runtime behavior
        else:
            confidence_basis = "inferred"
            base_confidence = 0.20

        reasoning.append(f"Confidence basis: {confidence_basis} ({int(base_confidence*100)}%).")

        # Build file_id → path map
        file_rows = list(db.execute(
            select(File.id, File.path).where(File.repository_id == repo_id)
        ).all())
        id_to_path = {row[0]: row[1] for row in file_rows}
        path_to_id = {row[1]: row[0] for row in file_rows}

        # Find files relevant to the question
        q_lower = question.lower()
        q_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", q_lower))

        relevant_file_ids: set[str] = set()
        for fid, path in id_to_path.items():
            name = path.split("/")[-1].lower()
            stem = name.rsplit(".", 1)[0] if "." in name else name
            if any(t in stem or t in path.lower() for t in q_tokens):
                relevant_file_ids.add(fid)

        # Also check symbol names
        sym_rows = list(db.execute(
            select(Symbol.name, Symbol.file_id).where(Symbol.repository_id == repo_id)
        ).all())
        for sym_name, sym_fid in sym_rows:
            if any(t in sym_name.lower() for t in q_tokens):
                relevant_file_ids.add(sym_fid)

        if not relevant_file_ids:
            reasoning.append("No files matched question tokens in graph.")
            return AgentResult(
                agent="flow",
                answer="Not found in repository context",
                confidence=0.0,
                confidence_basis=confidence_basis,
                evidence=[],
                limitations=[
                    "No files matched the question in the call graph.",
                    "Try asking about specific file names or function names.",
                ],
                reasoning_steps=reasoning,
            )

        reasoning.append(f"Found {len(relevant_file_ids)} relevant files in graph.")

        # BFS from relevant files to find execution paths
        # Prioritize call edges over import edges
        outgoing: dict[str, list[tuple[str, str]]] = defaultdict(list)  # src → [(tgt, etype)]
        incoming: dict[str, list[tuple[str, str]]] = defaultdict(list)  # tgt → [(src, etype)]

        for src, tgt, etype, sref, tref in edge_rows:
            outgoing[src].append((tgt, etype))
            incoming[tgt].append((src, etype))

        # Find paths from relevant files (BFS depth 3)
        path_evidence: list[dict] = []
        visited: set[str] = set()

        def _edge_priority(etype: str) -> int:
            if etype in self._CALL_TYPES: return 0
            if etype in self._SEMANTIC_TYPES: return 1
            if etype in self._IMPORT_TYPES: return 2
            return 3

        for start_fid in list(relevant_file_ids)[:5]:
            queue = [(start_fid, [start_fid], 0)]
            while queue:
                fid, path_so_far, depth = queue.pop(0)
                if depth >= 3 or fid in visited:
                    continue
                visited.add(fid)

                # Sort outgoing edges by priority (call first)
                edges_out = sorted(outgoing.get(fid, []), key=lambda x: _edge_priority(x[1]))
                for tgt, etype in edges_out[:4]:
                    if tgt not in visited:
                        new_path = path_so_far + [tgt]
                        path_evidence.append({
                            "from": id_to_path.get(fid, fid),
                            "to": id_to_path.get(tgt, tgt),
                            "edge_type": etype,
                            "depth": depth + 1,
                            "is_call": etype in self._CALL_TYPES,
                        })
                        queue.append((tgt, new_path, depth + 1))

        # Build answer from path evidence
        if not path_evidence:
            answer = f"Files related to '{question[:60]}' exist in the graph but have no outgoing connections."
            confidence = base_confidence * 0.5
        else:
            # Summarize the most important paths
            call_paths = [e for e in path_evidence if e["is_call"]]
            import_paths = [e for e in path_evidence if not e["is_call"]]

            lines = []
            if call_paths:
                lines.append(f"Call graph paths ({len(call_paths)} call edges found):")
                for e in call_paths[:5]:
                    lines.append(f"  {e['from'].split('/')[-1]} → {e['to'].split('/')[-1]} [{e['edge_type']}]")
            if import_paths and not call_paths:
                lines.append(f"Import-based paths ({len(import_paths)} import edges — compile-time only):")
                for e in import_paths[:5]:
                    lines.append(f"  {e['from'].split('/')[-1]} → {e['to'].split('/')[-1]} [{e['edge_type']}]")

            answer = "\n".join(lines) if lines else "Execution paths found but could not be summarized."
            confidence = base_confidence

        reasoning.append(f"Found {len(path_evidence)} path edges ({len([e for e in path_evidence if e['is_call']])} call edges).")

        limitations = []
        if confidence_basis == "import":
            limitations.append("Flow is based on import relationships only — runtime behavior is not verified.")
        if confidence_basis == "inferred":
            limitations.append("Flow is inferred from naming heuristics — low reliability.")
        if not path_evidence:
            limitations.append("No execution paths found from relevant files.")

        return AgentResult(
            agent="flow",
            answer=answer,
            confidence=confidence,
            confidence_basis=confidence_basis,
            evidence=path_evidence[:10],
            limitations=limitations,
            reasoning_steps=reasoning,
        )



# ---------------------------------------------------------------------------
# Code Agent — RAG-based code retrieval and grounding
# ---------------------------------------------------------------------------

class CodeAgent:
    """
    Answers questions using hybrid RAG (semantic + BM25 + rerank).
    Strictly grounded — never generates if context is missing.
    Supports file-scoped querying.
    """

    def run(
        self,
        repo_id: str,
        question: str,
        db: Session,
        file_id: str | None = None,
        top_k: int = 6,
    ) -> AgentResult:
        try:
            return self._retrieve_and_answer(repo_id, question, db, file_id, top_k)
        except Exception as e:
            logger.warning(f"CodeAgent failed: {e}")
            return AgentResult(
                agent="code",
                answer="Code retrieval unavailable.",
                confidence=0.0,
                confidence_basis="none",
                evidence=[],
                limitations=[f"Code agent error: {e}"],
                reasoning_steps=[],
            )

    def _retrieve_and_answer(
        self,
        repo_id: str,
        question: str,
        db: Session,
        file_id: str | None,
        top_k: int,
    ) -> AgentResult:
        from app.services.embedding_service import EmbeddingService

        reasoning: list[str] = []
        svc = EmbeddingService(db)

        # Hybrid search with optional file scope
        results = svc.hybrid_search(
            repository_id=repo_id,
            query=question,
            top_k=top_k,
            file_id=file_id,
        )

        reasoning.append(f"Hybrid search returned {len(results)} results.")

        if not results:
            return AgentResult(
                agent="code",
                answer=f"No relevant code found for: '{question[:60]}'.",
                confidence=0.0,
                confidence_basis="none",
                evidence=[],
                limitations=["No matching code chunks found. Repository may need re-indexing."],
                reasoning_steps=reasoning,
            )

        # Strict grounding check — require token overlap
        q_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", question.lower()))
        _COMMON = {"class","public","private","void","return","import","function",
                   "const","let","var","def","self","this","string","int","bool"}
        meaningful = q_tokens - _COMMON or q_tokens

        grounded_results = []
        for r in results:
            snippet = (r.get("snippet") or "").lower()
            overlap = sum(1 for t in meaningful if t in snippet)
            if overlap >= 1 or r.get("score", 0) >= 0.7:
                grounded_results.append(r)

        reasoning.append(f"Grounding check: {len(grounded_results)}/{len(results)} results are grounded.")

        if not grounded_results:
            return AgentResult(
                agent="code",
                answer=f"Retrieved {len(results)} chunks but none contain relevant context for '{question[:60]}'.",
                confidence=0.1,
                confidence_basis="rag",
                evidence=[],
                limitations=[
                    "Retrieved chunks do not contain query tokens.",
                    "The question may reference code not present in this repository.",
                ],
                reasoning_steps=reasoning,
            )

        # Build answer from top grounded results
        top = grounded_results[0]
        top_score = top.get("score", 0.0)
        top_path = (top.get("file_path") or "unknown").split("/")[-1]
        top_snippet = (top.get("snippet") or "")[:400]

        # Confidence based on retrieval quality
        if top_score >= 0.85:
            confidence = 0.85
        elif top_score >= 0.65:
            confidence = 0.65
        else:
            confidence = max(0.3, top_score)

        # Build structured answer
        answer_lines = [f"Found in {top_path} (score: {top_score:.2f}):"]
        answer_lines.append(f"```\n{top_snippet}\n```")
        if len(grounded_results) > 1:
            other_files = list(dict.fromkeys(
                r.get("file_path", "?").split("/")[-1]
                for r in grounded_results[1:4]
                if r.get("file_path")
            ))
            if other_files:
                answer_lines.append(f"Also relevant: {', '.join(other_files)}")

        answer = "\n".join(answer_lines)
        reasoning.append(f"Top result: {top_path} score={top_score:.2f}")

        limitations = []
        if confidence < 0.5:
            limitations.append("Low retrieval confidence — answer may be incomplete.")
        if file_id:
            limitations.append("Results restricted to a single file (file-scoped mode).")

        return AgentResult(
            agent="code",
            answer=answer,
            confidence=confidence,
            confidence_basis="rag",
            evidence=[{
                "file_path": r.get("file_path"),
                "file_id": r.get("file_id"),
                "score": r.get("score", 0),
                "chunk_type": r.get("chunk_type"),
                "start_line": r.get("start_line"),
                "end_line": r.get("end_line"),
                "snippet": (r.get("snippet") or "")[:200],
            } for r in grounded_results[:5]],
            limitations=limitations,
            reasoning_steps=reasoning,
        )


# ---------------------------------------------------------------------------
# Risk Agent — impact-based risk assessment
# ---------------------------------------------------------------------------

class RiskAgent:
    """
    Assesses risk and impact for questions about code changes.
    Uses dependency graph to find affected files.
    """

    def run(
        self,
        repo_id: str,
        question: str,
        db: Session,
        target_files: list[str] | None = None,
    ) -> AgentResult:
        try:
            return self._assess(repo_id, question, db, target_files)
        except Exception as e:
            logger.warning(f"RiskAgent failed: {e}")
            return AgentResult(
                agent="risk",
                answer="Not found in repository context",
                confidence=0.0,
                confidence_basis="none",
                evidence=[],
                limitations=[f"Risk agent error: {e}"],
                reasoning_steps=[],
            )

    def _assess(
        self,
        repo_id: str,
        question: str,
        db: Session,
        target_files: list[str] | None = None,
    ) -> AgentResult:
        from app.services.risk_service import RiskService

        reasoning: list[str] = []
        risk_svc = RiskService(db)

        # Get hotspots
        hotspots = risk_svc.get_hotspots(repo_id, limit=20)
        reasoning.append(f"Loaded {len(hotspots)} hotspot files.")

        if not hotspots:
            return AgentResult(
                agent="risk",
                answer="Not found in repository context",
                confidence=0.0,
                confidence_basis="risk",
                evidence=[],
                limitations=["No hotspot data — re-index to compute risk scores."],
                reasoning_steps=reasoning,
            )

        # If target_files provided (from CodeAgent), prioritize those
        relevant: list[dict] = []
        if target_files:
            target_names = {f.split("/")[-1].lower() for f in target_files}
            for h in hotspots:
                name = h["path"].split("/")[-1].lower()
                if name in target_names or any(f.lower() in h["path"].lower() for f in target_files):
                    relevant.append(h)
            if relevant:
                reasoning.append(f"Targeted {len(relevant)} hotspots from CodeAgent sources.")

        # Fall back to question-token matching
        if not relevant:
            q_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", question.lower()))
            for h in hotspots:
                name = h["path"].split("/")[-1].lower()
                if any(t in name or t in h["path"].lower() for t in q_tokens):
                    relevant.append(h)

        if not relevant:
            relevant = hotspots[:3]
            reasoning.append("No hotspots matched — using top-3 by risk score.")
        else:
            reasoning.append(f"Found {len(relevant)} relevant hotspots.")

        # Build impact analysis
        top = relevant[0]
        inbound = top.get("inbound_dependencies", 0)
        risk_score = top.get("risk_score", 0)
        risk_level = top.get("risk_level", "low")

        lines = [
            f"Risk assessment for `{top['path'].split('/')[-1]}`:",
            f"  Risk score: {risk_score:.1f} ({risk_level})",
            f"  {inbound} files depend on this file (blast radius).",
            f"  Complexity: {top.get('complexity_score', 0):.1f}, Dependencies: {top.get('dependency_score', 0):.1f}",
        ]
        if len(relevant) > 1:
            lines.append(f"\nOther relevant risk files: {', '.join(h['path'].split('/')[-1] for h in relevant[1:4])}")

        answer = "\n".join(lines)
        confidence = min(0.85, 0.4 + risk_score / 200.0)
        reasoning.append(f"Top risk: {top['path'].split('/')[-1]} score={risk_score:.1f} inbound={inbound}.")

        return AgentResult(
            agent="risk",
            answer=answer,
            confidence=confidence,
            confidence_basis="risk",
            evidence=[{"path": h["path"], "risk_score": h["risk_score"],
                       "risk_level": h["risk_level"], "inbound": h["inbound_dependencies"]}
                      for h in relevant[:5]],
            limitations=[] if relevant else ["No relevant risk data found for this question."],
            reasoning_steps=reasoning,
        )


# ---------------------------------------------------------------------------
# Debate System — challenges low-confidence reasoning
# ---------------------------------------------------------------------------

class DebateSystem:
    """
    Challenges agent outputs when confidence is low or reasoning conflicts.
    Purely deterministic — no LLM.
    """

    _LOW_CONFIDENCE_THRESHOLD = 0.40

    def debate(self, results: dict[str, AgentResult]) -> list[dict]:
        """
        Run debate between agents. Returns list of challenge dicts.
        """
        challenges: list[dict] = []

        flow = results.get("flow")
        code = results.get("code")
        risk = results.get("risk")

        # Challenge 1: Flow agent has import-only basis but claims execution path
        if flow and flow.confidence_basis == "import" and flow.confidence > 0.3:
            challenges.append({
                "challenger": "CodeAgent",
                "challenged": "FlowAgent",
                "claim": (
                    f"FlowAgent reports execution paths with {int(flow.confidence*100)}% confidence, "
                    "but the graph is import-based only. Import chains show compile-time dependencies, "
                    "not runtime execution. Confidence should be ≤35%."
                ),
                "resolution": "Flow confidence downgraded to import-basis level.",
                "downgrade": True,
                "new_confidence": min(flow.confidence, 0.35),
            })

        # Challenge 2: Code agent has low grounding but high score
        if code and code.confidence < self._LOW_CONFIDENCE_THRESHOLD and code.evidence:
            top_score = code.evidence[0].get("score", 0) if code.evidence else 0
            if top_score > 0.7:
                challenges.append({
                    "challenger": "FlowAgent",
                    "challenged": "CodeAgent",
                    "claim": (
                        f"CodeAgent has high retrieval score ({top_score:.2f}) but low grounding "
                        f"({int(code.confidence*100)}%). Retrieved chunks may not answer the question."
                    ),
                    "resolution": "Code answer flagged as potentially ungrounded.",
                    "downgrade": False,
                })

        # Challenge 3: Risk agent identifies high-risk file not mentioned by code agent
        if risk and code and risk.evidence:
            risk_files = {e["path"].split("/")[-1] for e in risk.evidence if e.get("risk_level") == "high"}
            code_files = {e.get("file_path", "").split("/")[-1] for e in code.evidence}
            uncovered = risk_files - code_files
            if uncovered:
                challenges.append({
                    "challenger": "RiskAgent",
                    "challenged": "CodeAgent",
                    "claim": (
                        f"High-risk files not covered by code retrieval: {', '.join(list(uncovered)[:3])}. "
                        "These files may be critical to the answer."
                    ),
                    "resolution": "Risk context added to final answer.",
                    "downgrade": False,
                })

        return challenges

    def adaptive_debate(
        self,
        results: dict[str, "AgentResult"],
        query_type: str,
    ) -> list[dict]:
        """
        Query-aware debate: challenges are selected based on what the query
        actually needs, not a static rule set.

        query_type: "execution" | "location" | "impact" | "explanation" | "general"
        """
        challenges: list[dict] = []

        flow = results.get("flow")
        code = results.get("code")
        risk = results.get("risk")

        # ── Execution queries need reliable call-graph data ───────────────────
        if query_type == "execution":
            if flow and flow.confidence_basis == "import" and flow.confidence > 0.2:
                challenges.append({
                    "challenger": "DebateSystem",
                    "challenged": "FlowAgent",
                    "claim": (
                        "FlowAgent is answering an execution query using import-only graph data. "
                        "Import chains show compile-time dependencies, not runtime call order. "
                        "Confidence should be ≤35%."
                    ),
                    "resolution": "Flow confidence downgraded to import-basis level.",
                    "downgrade": True,
                    "new_confidence": min(flow.confidence, 0.35),
                })
            if flow and flow.confidence_basis == "inferred":
                challenges.append({
                    "challenger": "DebateSystem",
                    "challenged": "FlowAgent",
                    "claim": (
                        "FlowAgent is using inferred naming heuristics for an execution query. "
                        "Inferred edges are unreliable for runtime behavior."
                    ),
                    "resolution": "Flow confidence capped at 0.20.",
                    "downgrade": True,
                    "new_confidence": min(flow.confidence, 0.20),
                })

        # ── Location queries need precise symbol/file matching ────────────────
        if query_type == "location":
            if code and code.confidence < 0.4:
                challenges.append({
                    "challenger": "DebateSystem",
                    "challenged": "CodeAgent",
                    "claim": (
                        f"CodeAgent has low confidence ({int(code.confidence*100)}%) for a location query. "
                        "Symbol or file may not be indexed or may use a different name."
                    ),
                    "resolution": "Code answer flagged as potentially incomplete.",
                    "downgrade": False,
                })
            # Check if code missed symbols that flow found
            if flow and code and flow.evidence and not code.evidence:
                challenges.append({
                    "challenger": "FlowAgent",
                    "challenged": "CodeAgent",
                    "claim": (
                        "FlowAgent found relevant files in the graph but CodeAgent found no matching chunks. "
                        "The file may be indexed but not embedded."
                    ),
                    "resolution": "Graph evidence used as fallback for location.",
                    "downgrade": False,
                })

        # ── Impact queries need risk data ─────────────────────────────────────
        if query_type == "impact":
            if risk and risk.confidence < 0.3:
                challenges.append({
                    "challenger": "DebateSystem",
                    "challenged": "RiskAgent",
                    "claim": (
                        f"RiskAgent has low confidence ({int(risk.confidence*100)}%) for an impact query. "
                        "Dependency graph may be sparse."
                    ),
                    "resolution": "Risk answer flagged as potentially incomplete.",
                    "downgrade": False,
                })

        # ── Universal: low grounding check ───────────────────────────────────
        if code and code.confidence < 0.35 and code.evidence:
            top_score = code.evidence[0].get("score", 0) if code.evidence else 0
            if top_score > 0.6:
                challenges.append({
                    "challenger": "DebateSystem",
                    "challenged": "CodeAgent",
                    "claim": (
                        f"CodeAgent retrieval score is {top_score:.2f} but grounding confidence is "
                        f"{int(code.confidence*100)}%. Retrieved chunks may not answer the question."
                    ),
                    "resolution": "Code answer flagged as low-grounding.",
                    "downgrade": False,
                })

        # ── Universal: risk files not covered by code ─────────────────────────
        if risk and code and risk.evidence:
            risk_files = {e.get("path", "").split("/")[-1] for e in risk.evidence
                          if e.get("risk_level") == "high"}
            code_files = {e.get("file_path", "").split("/")[-1] for e in code.evidence}
            uncovered = risk_files - code_files
            if uncovered:
                challenges.append({
                    "challenger": "RiskAgent",
                    "challenged": "CodeAgent",
                    "claim": (
                        f"High-risk files not covered by code retrieval: "
                        f"{', '.join(list(uncovered)[:3])}. These may be critical to the answer."
                    ),
                    "resolution": "Risk context added to final answer.",
                    "downgrade": False,
                })

        # Apply downgrades
        for ch in challenges:
            if ch.get("downgrade"):
                agent_name = ch["challenged"].lower().replace("agent", "")
                if agent_name in results:
                    results[agent_name].confidence = ch["new_confidence"]

        return challenges


# ---------------------------------------------------------------------------
# Coordinator Agent — merges outputs with confidence weighting
# ---------------------------------------------------------------------------

class CoordinatorAgent:
    """
    Merges agent outputs into a structured final response.
    Uses confidence weighting to prioritize reliable agents.
    Optionally uses LLM for synthesis (falls back to deterministic).
    """

    def coordinate(
        self,
        question: str,
        results: dict[str, AgentResult],
        challenges: list[dict],
    ) -> dict:
        """
        Merge agent outputs into structured response.
        Returns: {answer, confidence, agent_insights, limitations, debate_summary}
        """
        # Apply debate downgrades
        for ch in challenges:
            if ch.get("downgrade"):
                agent_name = ch["challenged"].lower().replace("agent", "")
                if agent_name in results:
                    results[agent_name].confidence = ch["new_confidence"]

        # Weight agents by confidence
        weighted: list[tuple[float, AgentResult]] = []
        for name, result in results.items():
            if result.confidence > 0.1 and result.answer and "unavailable" not in result.answer.lower():
                weighted.append((result.confidence, result))

        weighted.sort(key=lambda x: -x[0])

        if not weighted:
            return {
                "answer": "Not found in repository context",
                "reason": "No relevant indexed data",
                "confidence": 0.0,
                "confidence_label": "none",
                "agent_insights": [],
                "limitations": ["All agents returned low-confidence or empty results."],
                "debate_summary": [],
                "sources": [],
            }

        # Try LLM synthesis if available
        llm_answer = self._try_llm_synthesis(question, weighted, challenges)

        if llm_answer:
            final_answer = llm_answer
            synthesis_method = "llm"
        else:
            # Deterministic synthesis: use highest-confidence agent's answer
            # with supplementary context from others
            primary = weighted[0][1]
            final_answer = primary.answer

            # Append supplementary insights from other agents
            supplements = []
            for conf, result in weighted[1:3]:
                if result.agent != primary.agent and conf >= 0.3:
                    short = result.answer[:200].split("\n")[0]
                    supplements.append(f"[{result.agent.title()} Agent]: {short}")
            if supplements:
                final_answer += "\n\n" + "\n".join(supplements)
            synthesis_method = "deterministic"

        # Compute overall confidence
        if weighted:
            top_conf = weighted[0][0]
            avg_conf = sum(c for c, _ in weighted) / len(weighted)
            overall_conf = top_conf * 0.7 + avg_conf * 0.3
        else:
            overall_conf = 0.0

        # Confidence label
        if overall_conf >= 0.75:
            conf_label = "high"
        elif overall_conf >= 0.45:
            conf_label = "medium"
        else:
            conf_label = "low"

        # Collect all limitations
        all_limitations: list[str] = []
        seen_lim: set[str] = set()
        for _, result in weighted:
            for lim in result.limitations:
                if lim not in seen_lim:
                    seen_lim.add(lim)
                    all_limitations.append(lim)

        # Collect sources
        sources: list[dict] = []
        seen_paths: set[str] = set()
        for _, result in weighted:
            for ev in result.evidence[:3]:
                path = ev.get("file_path") or ev.get("path") or ev.get("from", "")
                if path and path not in seen_paths:
                    seen_paths.add(path)
                    sources.append({
                        "path": path,
                        "agent": result.agent,
                        "score": ev.get("score", 0),
                    })

        return {
            "answer": final_answer,
            "confidence": round(overall_conf, 2),
            "confidence_label": conf_label,
            "synthesis_method": synthesis_method,
            "agent_insights": [r.to_dict() for _, r in weighted],
            "limitations": all_limitations[:5],
            "debate_summary": [
                {"challenger": ch["challenger"], "claim": ch["claim"][:120],
                 "resolution": ch["resolution"]}
                for ch in challenges
            ],
            "sources": sources[:8],
        }

    def _try_llm_synthesis(
        self,
        question: str,
        weighted: list[tuple[float, AgentResult]],
        challenges: list[dict],
    ) -> str | None:
        """Try LLM synthesis. Returns None if LLM unavailable."""
        try:
            from app.llm.providers import get_chat_provider
            provider = get_chat_provider()
            if not provider:
                return None

            # Build context from agent outputs
            ctx_parts = []
            for conf, result in weighted[:3]:
                ctx_parts.append(
                    f"[{result.agent.upper()} AGENT — confidence {int(conf*100)}%]\n"
                    f"{result.answer[:300]}"
                )

            if challenges:
                ctx_parts.append(
                    "[DEBATE]\n" + "\n".join(
                        f"• {ch['challenger']} challenges {ch['challenged']}: {ch['claim'][:100]}"
                        for ch in challenges[:2]
                    )
                )

            system = (
                "You are a code intelligence assistant. "
                "Synthesize the agent outputs below into a single, grounded answer. "
                "Be concise. Never invent information not present in the agent outputs. "
                "If confidence is low, say so explicitly."
            )
            user = f"Question: {question}\n\n" + "\n\n".join(ctx_parts)

            answer = provider.answer(system, user)
            return answer.strip() if answer else None
        except Exception as e:
            logger.debug(f"LLM synthesis failed: {e}")
            return None


# ---------------------------------------------------------------------------
# Multi-Agent Orchestrator — TRUE sequential collaboration
# ---------------------------------------------------------------------------

def _classify_query(question: str) -> str:
    """Classify query type for adaptive debate routing."""
    q = question.lower()
    if any(w in q for w in ("how does", "execution", "flow", "path", "call", "run", "start", "boot")):
        return "execution"
    if any(w in q for w in ("where is", "find", "locate", "which file", "defined", "declared")):
        return "location"
    if any(w in q for w in ("risk", "impact", "change", "break", "affect", "depend")):
        return "impact"
    if any(w in q for w in ("what does", "explain", "describe", "purpose", "why")):
        return "explanation"
    return "general"


def calibrate_confidence(
    base: float,
    grounding_score: float,
    debate_flags: list[str],
) -> float:
    """
    Calibrate confidence based on grounding quality and debate outcomes.
    Applies multiplicative penalties for each weakness detected.
    """
    result = base
    if grounding_score < 0.4:
        result *= 0.5
    if "low_grounding" in debate_flags:
        result *= 0.7
    if "import_only_flow" in debate_flags:
        result *= 0.6
    if "no_call_edges" in debate_flags:
        result *= 0.5
    if "symbol_miss" in debate_flags:
        result *= 0.8
    return round(max(0.0, min(1.0, result)), 2)


class AskAgentOrchestrator:
    """
    TRUE sequential multi-agent collaboration:
    1. FlowAgent runs first → extracts graph paths
    2. CodeAgent uses graph hints from FlowAgent → grounded retrieval
    3. RiskAgent uses CodeAgent sources → targeted risk assessment
    4. DebateSystem challenges based on query type
    5. CoordinatorAgent merges with calibrated confidence
    """

    def __init__(self, db: Session):
        self.db = db
        self.flow_agent = FlowAgent()
        self.code_agent = CodeAgent()
        self.risk_agent = RiskAgent()
        self.debate = DebateSystem()
        self.coordinator = CoordinatorAgent()

    def run(
        self,
        repo_id: str,
        question: str,
        file_id: str | None = None,
        strict_grounding: bool = False,
    ) -> dict:
        """
        Run agents sequentially with cross-agent context injection.
        Each agent receives outputs from previous agents as hints.
        """
        query_type = _classify_query(question)

        # ── Pass 1: FlowAgent — graph-based path extraction ───────────────────
        flow_result = self.flow_agent.run(repo_id, question, self.db)

        # Extract graph path hints for CodeAgent
        graph_path_hints: list[str] = []
        for ev in flow_result.evidence[:5]:
            if ev.get("from"):
                graph_path_hints.append(ev["from"])
            if ev.get("to"):
                graph_path_hints.append(ev["to"])
        graph_path_hints = list(dict.fromkeys(graph_path_hints))  # deduplicate

        # ── Pass 2: CodeAgent — RAG with graph hints injected ─────────────────
        # Augment question with graph context to improve retrieval precision
        augmented_question = question
        if graph_path_hints and flow_result.confidence > 0.3:
            hint_names = [p.split("/")[-1] for p in graph_path_hints[:3]]
            augmented_question = f"{question} [graph context: {', '.join(hint_names)}]"

        code_result = self.code_agent.run(
            repo_id, augmented_question, self.db, file_id=file_id
        )

        # Strict grounding check after CodeAgent
        if strict_grounding and code_result.confidence < 0.20:
            return {
                "answer": "Not found in repository context",
                "reason": "No relevant indexed data",
                "confidence": 0.0,
                "confidence_label": "none",
                "mode": "not_found",
                "query_type": query_type,
                "agent_insights": [flow_result.to_dict(), code_result.to_dict()],
                "limitations": ["Strict grounding enabled — no relevant context found."],
                "debate_summary": [],
                "sources": [],
            }

        # Extract source files from CodeAgent for RiskAgent targeting
        code_source_files: list[str] = []
        for ev in code_result.evidence[:5]:
            fp = ev.get("file_path") or ev.get("path") or ""
            if fp:
                code_source_files.append(fp)

        # ── Pass 3: RiskAgent — targeted to CodeAgent sources ─────────────────
        risk_result = self.risk_agent.run(
            repo_id, question, self.db,
            target_files=code_source_files or None,
        )

        results = {"flow": flow_result, "code": code_result, "risk": risk_result}

        # ── Pass 4: Adaptive Debate ────────────────────────────────────────────
        challenges = self.debate.adaptive_debate(results, query_type)

        # ── Pass 5: Confidence Calibration ────────────────────────────────────
        debate_flags = []
        for ch in challenges:
            if "import" in ch.get("claim", "").lower():
                debate_flags.append("import_only_flow")
            if "grounding" in ch.get("claim", "").lower():
                debate_flags.append("low_grounding")
            if "symbol" in ch.get("claim", "").lower():
                debate_flags.append("symbol_miss")
            if "call" in ch.get("claim", "").lower() and "no" in ch.get("claim", "").lower():
                debate_flags.append("no_call_edges")

        grounding_score = code_result.confidence
        flow_result.confidence = calibrate_confidence(
            flow_result.confidence, grounding_score, debate_flags
        )
        code_result.confidence = calibrate_confidence(
            code_result.confidence, grounding_score, debate_flags
        )

        # ── Pass 6: Coordinate ────────────────────────────────────────────────
        response = self.coordinator.coordinate(question, results, challenges)
        response["mode"] = "multi_agent"
        response["query_type"] = query_type
        response["collaboration_trace"] = {
            "graph_hints_used": len(graph_path_hints),
            "code_sources_used": len(code_source_files),
            "debate_flags": debate_flags,
            "query_type": query_type,
        }
        return response

    def stream(
        self,
        repo_id: str,
        question: str,
        file_id: str | None = None,
        strict_grounding: bool = False,
    ) -> Generator[str, None, None]:
        """
        Stream multi-agent reasoning as SSE events — Copilot-like progressive disclosure.

        Events:
          thinking      — reasoning step description
          flow_insight  — FlowAgent result
          code_insight  — CodeAgent result
          risk_insight  — RiskAgent result
          debate        — debate challenges
          calibration   — confidence calibration applied
          final         — complete structured response
          done          — stream complete
        """
        import json

        query_type = _classify_query(question)
        yield json.dumps({"event": "start", "data": {"question": question, "query_type": query_type}})

        # ── Pass 1: Flow ──────────────────────────────────────────────────────
        yield json.dumps({"event": "thinking", "data": {
            "step": "flow",
            "message": f"Analyzing execution graph for '{question[:50]}...'",
        }})
        flow_result = self.flow_agent.run(repo_id, question, self.db)
        graph_path_hints = list(dict.fromkeys(
            p for ev in flow_result.evidence[:5]
            for p in [ev.get("from", ""), ev.get("to", "")] if p
        ))
        yield json.dumps({"event": "flow_insight", "data": {
            "agent": "flow",
            "confidence": flow_result.confidence,
            "confidence_basis": flow_result.confidence_basis,
            "paths_found": len(flow_result.evidence),
            "summary": flow_result.answer[:150],
            "reasoning": flow_result.reasoning_steps[:2],
        }})

        # ── Pass 2: Code ──────────────────────────────────────────────────────
        hint_names = [p.split("/")[-1] for p in graph_path_hints[:3]]
        augmented = f"{question} [graph context: {', '.join(hint_names)}]" if hint_names and flow_result.confidence > 0.3 else question
        yield json.dumps({"event": "thinking", "data": {
            "step": "code",
            "message": f"Retrieving relevant code{' (guided by graph)' if hint_names else ''}...",
        }})
        code_result = self.code_agent.run(repo_id, augmented, self.db, file_id=file_id)
        code_source_files = list(dict.fromkeys(
            ev.get("file_path") or ev.get("path") or ""
            for ev in code_result.evidence[:5] if ev.get("file_path") or ev.get("path")
        ))

        if strict_grounding and code_result.confidence < 0.20:
            yield json.dumps({"event": "not_found", "data": {
                "answer": "Not found in repository context",
                "confidence": 0.0,
            }})
            yield json.dumps({"event": "done", "data": {}})
            return

        yield json.dumps({"event": "code_insight", "data": {
            "agent": "code",
            "confidence": code_result.confidence,
            "confidence_basis": code_result.confidence_basis,
            "chunks_found": len(code_result.evidence),
            "summary": code_result.answer[:150],
            "sources": code_source_files[:3],
        }})

        # ── Pass 3: Risk ──────────────────────────────────────────────────────
        yield json.dumps({"event": "thinking", "data": {
            "step": "risk",
            "message": f"Evaluating risks{' in ' + ', '.join(f.split('/')[-1] for f in code_source_files[:2]) if code_source_files else ''}...",
        }})
        risk_result = self.risk_agent.run(repo_id, question, self.db, target_files=code_source_files or None)
        yield json.dumps({"event": "risk_insight", "data": {
            "agent": "risk",
            "confidence": risk_result.confidence,
            "confidence_basis": risk_result.confidence_basis,
            "summary": risk_result.answer[:150],
        }})

        results = {"flow": flow_result, "code": code_result, "risk": risk_result}

        # ── Pass 4: Adaptive Debate ───────────────────────────────────────────
        yield json.dumps({"event": "thinking", "data": {
            "step": "debate",
            "message": "Running adaptive debate to validate reasoning...",
        }})
        challenges = self.debate.adaptive_debate(results, query_type)

        # ── Pass 5: Confidence Calibration ────────────────────────────────────
        debate_flags = []
        for ch in challenges:
            claim = ch.get("claim", "").lower()
            if "import" in claim: debate_flags.append("import_only_flow")
            if "grounding" in claim: debate_flags.append("low_grounding")
            if "symbol" in claim: debate_flags.append("symbol_miss")

        flow_result.confidence = calibrate_confidence(flow_result.confidence, code_result.confidence, debate_flags)
        code_result.confidence = calibrate_confidence(code_result.confidence, code_result.confidence, debate_flags)

        if challenges:
            yield json.dumps({"event": "debate", "data": {
                "challenges": [{"challenger": ch["challenger"], "claim": ch["claim"][:100]} for ch in challenges],
                "flags": debate_flags,
            }})

        if debate_flags:
            yield json.dumps({"event": "calibration", "data": {
                "flags_applied": debate_flags,
                "flow_confidence_after": flow_result.confidence,
                "code_confidence_after": code_result.confidence,
            }})

        # ── Pass 6: Coordinate ────────────────────────────────────────────────
        yield json.dumps({"event": "thinking", "data": {
            "step": "coordinator",
            "message": "Synthesizing final answer from all agents...",
        }})
        response = self.coordinator.coordinate(question, results, challenges)
        response["mode"] = "multi_agent"
        response["query_type"] = query_type
        response["collaboration_trace"] = {
            "graph_hints_used": len(graph_path_hints),
            "code_sources_used": len(code_source_files),
            "debate_flags": debate_flags,
        }

        # Stream answer tokens
        answer = response.get("answer", "")
        words = answer.split()
        chunk_size = 6
        for i in range(0, len(words), chunk_size):
            chunk = " ".join(words[i:i + chunk_size])
            yield json.dumps({"event": "token", "data": {"text": chunk + " "}})

        yield json.dumps({"event": "final", "data": response})
        yield json.dumps({"event": "done", "data": {}})
