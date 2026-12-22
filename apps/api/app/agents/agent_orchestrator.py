"""
AgentOrchestrator — Two-pass multi-agent collaboration system.

Pass 1: All deterministic agents run independently in parallel.
Pass 2: Each agent refines its output using shared context from all other agents.
Coordinator: Uses refined outputs for synthesis.

IMPORTANT: Each agent gets its own SQLAlchemy session (thread-safe).
Refine phase runs sequentially (fast, no DB access needed).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.llm_helper import clear_run_context, set_run_context
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.utils.path_utils import sanitize_repo_path, sanitize_user_text

from app.agents.architecture_agent import ArchitectureAgent
from app.agents.coordinator_agent import CoordinatorAgent
from app.agents.documentation_agent import DocumentationAgent
from app.agents.flow_agent import FlowAgent
from app.agents.onboarding_agent import OnboardingAgent
from app.agents.refactor_agent import RefactorAgent
from app.agents.risk_agent import RiskAgent
from app.agents.test_agent import TestAgent
from app.agents.v2.repository_intelligence_agent import RepositoryIntelligenceAgent
from app.agents.v2.architecture_agent import ArchitectureAgentV2
from app.agents.v2.dependency_agent import DependencyAgentV2
from app.agents.v2.workflow_agent import WorkflowAgentV2
from app.agents.v2.reliability_agent import ReliabilityAgent
from app.agents.v2.security_agent import SecurityAgent
from app.agents.v2.performance_agent import PerformanceAgent
from app.agents.v2.quality_agent import QualityAgent
from app.agents.v2.critic_agent import CriticAgent
from app.agents.v2.evidence import Finding, filter_actionable
from app.db.session import SessionLocal

logger = logging.getLogger(__name__)

# Per-agent timeout in seconds
_AGENT_TIMEOUT = 30


# ---------------------------------------------------------------------------
# Agent Debate System (Pass 3) — deterministic, no LLM
# ---------------------------------------------------------------------------

def _run_agent_debate(refined: dict, coordinator: dict) -> dict:
    """
    Agents challenge each other's conclusions.
    Coordinator resolves conflicts and may downgrade confidence.

    Rules:
    - Flow Agent challenges Risk Agent if risk files are on critical paths
      but flow confidence is low (can't verify the path is real)
    - Risk Agent challenges Test Agent if high-risk files are untested
    - Test Agent challenges Coordinator if health_score is high but test=0%
    - Coordinator resolves: downgrades if challenges are valid

    Returns a debate_log dict. Never raises.
    """
    try:
        flow = refined.get("flow", {})
        risk = refined.get("risk", {})
        test = refined.get("test", {})

        challenges: list[dict] = []
        resolutions: list[str] = []
        downgrade_amount = 0
        confidence_downgraded = False

        # ── Challenge 1: Flow Agent vs Risk Agent ─────────────────────────────
        # "You say these files are on critical paths, but my flow confidence is low.
        #  I can't verify those paths are real."
        flow_conf = flow.get("confidence", 0)
        flow_basis = flow.get("confidence_basis", "unknown")
        risks_on_path = [r for r in risk.get("top_risks", []) if r.get("is_on_critical_path")]

        if risks_on_path and flow_conf < 0.50 and flow_basis in ("import", "inferred", "no_edges"):
            challenge = {
                "challenger": "Flow Agent",
                "challenged": "Risk Agent",
                "claim": f"Risk Agent identified {len(risks_on_path)} file(s) as 'on critical path', "
                         f"but flow confidence is only {int(flow_conf*100)}% ({flow_basis.replace('_', ' ')}). "
                         "These paths may not reflect actual runtime execution.",
                "severity": "medium",
            }
            challenges.append(challenge)
            resolution = (
                f"Coordinator: Flow Agent's challenge is valid. "
                f"Critical-path risk claims downgraded — flow basis is '{flow_basis}', "
                "not verified runtime data. Risk scores remain but path claims are marked uncertain."
            )
            resolutions.append(resolution)
            downgrade_amount += 5
            confidence_downgraded = True

        # ── Challenge 2: Risk Agent vs Test Agent ─────────────────────────────
        # "You report test coverage, but the highest-risk files are all untested.
        #  The coverage number is misleading."
        test_ratio = test.get("test_ratio", 0)
        high_risk_untested = [
            r for r in risk.get("top_risks", [])
            if r.get("risk_level") == "high" and r.get("is_untested", False)
        ]

        if high_risk_untested and test_ratio > 0.05:
            challenge = {
                "challenger": "Risk Agent",
                "challenged": "Test Agent",
                "claim": f"Test Agent reports {int(test_ratio*100)}% test coverage, "
                         f"but {len(high_risk_untested)} high-risk file(s) are completely untested. "
                         "Coverage ratio is misleading — critical code is unprotected.",
                "severity": "high",
            }
            challenges.append(challenge)
            resolution = (
                f"Coordinator: Risk Agent's challenge upheld. "
                f"Test coverage of {int(test_ratio*100)}% does not protect the highest-risk files. "
                "Effective coverage for critical paths is near 0%."
            )
            resolutions.append(resolution)
            downgrade_amount += 8
            confidence_downgraded = True

        # ── Challenge 3: Test Agent vs Coordinator ────────────────────────────
        # "Coordinator gave a high health score, but test coverage is 0%.
        #  A system with no tests cannot be called healthy."
        health_score = coordinator.get("health_score", 0) or 0
        test_count = test.get("total_test_files", 0)

        if test_count == 0 and health_score >= 70:
            challenge = {
                "challenger": "Test Agent",
                "challenged": "Coordinator",
                "claim": f"Coordinator assigned health score {health_score}/100, "
                         "but zero test files exist. "
                         "A system with no automated tests cannot be considered healthy — "
                         "reliability is unverifiable.",
                "severity": "high",
            }
            challenges.append(challenge)
            resolution = (
                f"Coordinator: Test Agent's challenge accepted. "
                f"Health score downgraded from {health_score} — "
                "zero test coverage is a fundamental reliability gap that overrides other positive signals."
            )
            resolutions.append(resolution)
            downgrade_amount += 10
            confidence_downgraded = True

        # ── Build final resolution ────────────────────────────────────────────
        if not challenges:
            final_resolution = "No conflicts detected. All agents agree on system state."
        else:
            final_resolution = " | ".join(resolutions)

        return {
            "challenges": challenges,
            "resolution": final_resolution,
            "confidence_downgraded": confidence_downgraded,
            "downgrade_amount": downgrade_amount,
            "challenge_count": len(challenges),
        }

    except Exception as e:
        logger.warning(f"_run_agent_debate failed: {e}")
        return {
            "challenges": [],
            "resolution": "Debate system encountered an error.",
            "confidence_downgraded": False,
            "downgrade_amount": 0,
            "challenge_count": 0,
        }


# ---------------------------------------------------------------------------
# Confidence Evolution Tracking (Part 6)
# ---------------------------------------------------------------------------

def _compute_confidence_evolution(repo_id: str, current_coordinator: dict) -> dict:
    """
    Compare current health score against the previous stored result for this repo.
    Reads the existing agent_result row BEFORE it gets overwritten by the new run.
    Returns evolution dict showing before/after/delta.
    Never raises.
    """
    try:
        from app.db.session import SessionLocal
        from app.db.models.agent_result import AgentResult
        import json as _json

        db = SessionLocal()
        try:
            # Read the CURRENT stored result (before the new one is written)
            existing = db.query(AgentResult).filter(
                AgentResult.repository_id == repo_id,
                AgentResult.status == "completed",
            ).first()

            if not existing or not existing.result_json:
                return {
                    "has_previous": False,
                    "message": "First analysis run — no previous data to compare.",
                }

            prev_data = _json.loads(existing.result_json)
            prev_score = prev_data.get("coordinator", {}).get("health_score")
            prev_generated = existing.generated_at.isoformat() if existing.generated_at else None

            current_score = current_coordinator.get("health_score")

            if prev_score is None or current_score is None:
                return {"has_previous": False, "message": "Score data unavailable for comparison."}

            delta = current_score - prev_score
            if delta > 5:
                trend = "improved"
                message = f"Confidence improved: {prev_score}% → {current_score}% (+{delta})"
            elif delta < -5:
                trend = "declined"
                message = f"Confidence declined: {prev_score}% → {current_score}% ({delta})"
            else:
                trend = "stable"
                message = f"Confidence stable: {prev_score}% → {current_score}% ({delta:+d})"

            return {
                "has_previous": True,
                "previous_score": prev_score,
                "current_score": current_score,
                "delta": delta,
                "trend": trend,
                "message": message,
                "previous_run_at": prev_generated,
            }
        finally:
            db.close()

    except Exception as e:
        logger.debug(f"_compute_confidence_evolution failed: {e}")
        return {"has_previous": False, "message": "Evolution tracking unavailable."}


def _run_agent_isolated(agent_name: str, agent_cls, repo_id: str) -> dict:
    """
    Run a single agent with its own DB session.
    Each call creates and closes its own session — thread-safe.
    """
    db = SessionLocal()
    try:
        agent = agent_cls()
        result = agent.run(repo_id, db)
        return result
    except Exception as e:
        logger.error(f"Agent '{agent_name}' raised: {e}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "summary": f"{agent_name} analysis failed.",
        }
    finally:
        db.close()


def _run_refine(agent_name: str, agent_cls, base: dict, context: dict) -> dict:
    """
    Run the refine() pass for a single agent.
    No DB access — purely in-memory cross-referencing.
    """
    try:
        agent = agent_cls()
        return agent.refine(base, context)
    except Exception as e:
        logger.warning(f"Agent '{agent_name}' refine raised: {e}")
        return {**base, "collaboration_status": "error", "collaboration_error": str(e)}


class AgentOrchestrator:
    """Orchestrates two-pass multi-agent collaboration."""

    def __init__(self, db: Session):
        self.db = db
        self.coordinator = CoordinatorAgent()

    def _analyze_objective(
        self,
        repo_id: str,
        objective: str | None,
        anchors: list[str] | None,
    ) -> dict | None:
        """Deterministically resolve user-defined objective/anchor symbols and files with verified code evidence."""
        clean_obj = (objective or "").strip()
        clean_anchors = [a.strip() for a in (anchors or []) if a and a.strip()]
        if not clean_obj and not clean_anchors:
            return None

        # Extract candidate symbol/file tokens from objective if no explicit anchors provided
        terms = list(clean_anchors)
        if not terms and clean_obj:
            for m in re.findall(r"`([^`]{2,100})`", clean_obj):
                if m not in terms:
                    terms.append(m)
            for m in re.findall(r"\b[A-Za-z_][A-Za-z0-9_./-]*\.[A-Za-z0-9_]+\b", clean_obj):
                if m not in terms:
                    terms.append(m)
        terms = terms[:12]

        db = SessionLocal()
        findings: list[dict] = []
        matched_items: list[dict] = []
        try:
            for term in terms:
                # 1. File match
                f_obj = db.scalars(
                    select(File).where(
                        File.repository_id == repo_id,
                        (File.path == term) | (File.path.ilike(f"%{term}%")),
                    ).limit(2)
                ).first()

                # 2. Symbol match
                syms = list(
                    db.scalars(
                        select(Symbol).where(
                            Symbol.repository_id == repo_id,
                            (Symbol.qualified_name == term)
                            | (Symbol.name == term)
                            | (Symbol.qualified_name.endswith(f".{term}")),
                        ).limit(3)
                    ).all()
                )
                if syms:
                    for sym in syms[:2]:
                        sf = db.get(File, sym.file_id) if sym.file_id else None
                        rel_path = sanitize_repo_path(sf.path if sf else "", repo_id=repo_id)
                        lines = (sf.content or "").splitlines() if (sf and sf.content) else []
                        s_line = max(1, sym.start_line or 1)
                        e_line = min(len(lines) or s_line, max(s_line, min(sym.end_line or s_line, s_line + 15)))
                        snippet = "\n".join(lines[s_line - 1 : e_line])[:500] if lines else ""
                        in_edges = list(
                            db.scalars(
                                select(SymbolEdge).where(
                                    SymbolEdge.repository_id == repo_id,
                                    SymbolEdge.target_symbol_id == sym.id,
                                ).limit(6)
                            ).all()
                        )
                        out_edges = list(
                            db.scalars(
                                select(SymbolEdge).where(
                                    SymbolEdge.repository_id == repo_id,
                                    SymbolEdge.source_symbol_id == sym.id,
                                ).limit(6)
                            ).all()
                        )
                        edge_notes = []
                        for e in in_edges:
                            src_s = db.get(Symbol, e.source_symbol_id)
                            if src_s:
                                edge_notes.append(f"in:{e.edge_type}({e.status}) <- {src_s.qualified_name or src_s.name}")
                        for e in out_edges:
                            tgt_s = db.get(Symbol, e.target_symbol_id)
                            if tgt_s:
                                edge_notes.append(f"out:{e.edge_type}({e.status}) -> {tgt_s.qualified_name or tgt_s.name}")
                        matched_items.append({
                            "term": term,
                            "kind": "symbol",
                            "name": sym.qualified_name or sym.name,
                            "file": rel_path,
                            "start_line": s_line,
                            "end_line": sym.end_line or s_line,
                            "relations": edge_notes,
                        })
                        findings.append({
                            "id": f"obj-{sym.id[:8]}",
                            "agent": "objective",
                            "finding": f"Anchor symbol `{sym.qualified_name or sym.name}` located in {rel_path}:{s_line}",
                            "severity": "info",
                            "confidence": 95,
                            "source_label": "FACT",
                            "verified": "verified",
                            "verification_note": "Directly resolved from indexed symbol graph.",
                            "impact": (
                                "Observed relationships: " + "; ".join(edge_notes)
                                if edge_notes
                                else "No indexed incoming/outgoing symbol relationships found."
                            ),
                            "recommendation": "Inspect static vs possible-runtime edges before modifying this anchor.",
                            "tags": ["objective", "anchor", sym.symbol_type or "symbol"],
                            "evidence": [{
                                "file": rel_path,
                                "start_line": s_line,
                                "end_line": e_line,
                                "symbol": sym.qualified_name or sym.name,
                                "snippet": snippet,
                                "reason": f"Matches user-requested anchor '{term}'.",
                            }],
                        })
                elif f_obj:
                    rel_path = sanitize_repo_path(f_obj.path, repo_id=repo_id)
                    lines = (f_obj.content or "").splitlines()
                    snippet = "\n".join(lines[:15])[:500]
                    matched_items.append({
                        "term": term,
                        "kind": "file",
                        "name": rel_path,
                        "file": rel_path,
                        "start_line": 1,
                        "end_line": min(len(lines), 15) if lines else 1,
                    })
                    findings.append({
                        "id": f"obj-file-{f_obj.id[:8]}",
                        "agent": "objective",
                        "finding": f"Anchor file `{rel_path}` resolved ({len(lines)} lines)",
                        "severity": "info",
                        "confidence": 95,
                        "source_label": "FACT",
                        "verified": "verified",
                        "verification_note": "Directly resolved from indexed repository files.",
                        "impact": f"Relevant to objective: {clean_obj[:200]}",
                        "recommendation": "Review symbols and dependency links inside this file.",
                        "tags": ["objective", "file"],
                        "evidence": [{
                            "file": rel_path,
                            "start_line": 1,
                            "end_line": min(len(lines), 15) if lines else 1,
                            "snippet": snippet,
                            "reason": f"Matches user-requested file anchor '{term}'.",
                        }],
                    })

            if not findings:
                return {
                    "status": "completed",
                    "agent": "objective",
                    "objective": clean_obj,
                    "anchors": clean_anchors,
                    "matched": [],
                    "findings": [],
                    "findings_count": 0,
                    "severity_counts": {},
                    "note": (
                        "No exact symbol or file matches were found for the requested objective anchors. "
                        "Try passing exact file paths or symbol names."
                    ),
                }

            return {
                "status": "completed",
                "agent": "objective",
                "objective": clean_obj,
                "anchors": clean_anchors,
                "matched": matched_items,
                "findings": findings,
                "findings_count": len(findings),
                "severity_counts": {"info": len(findings)},
            }
        except Exception as exc:
            logger.warning(f"[Orchestrator] Objective analysis failed: {exc}")
            return {
                "status": "error",
                "agent": "objective",
                "objective": clean_obj,
                "anchors": clean_anchors,
                "findings": [],
                "findings_count": 0,
                "error": sanitize_user_text(str(exc), repo_id=repo_id),
            }
        finally:
            db.close()

    def _sanitize_evidence_and_text(self, repo_id: str, obj: object) -> object:
        if isinstance(obj, str):
            return sanitize_user_text(obj, repo_id=repo_id)
        if isinstance(obj, list):
            return [self._sanitize_evidence_and_text(repo_id, x) for x in obj]
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k == "file" and isinstance(v, str):
                    out[k] = sanitize_repo_path(v, repo_id=repo_id)
                else:
                    out[k] = self._sanitize_evidence_and_text(repo_id, v)
            return out
        return obj

    def run(
        self,
        repo_id: str,
        *,
        objective: str | None = None,
        anchors: list[str] | None = None,
        cancel_event: threading.Event | None = None,
        run_id: str | None = None,
        include_llm: bool = True,
        total_timeout: float = 150.0,
    ) -> dict:
        """
        Run full two-pass multi-agent analysis with scheduling, progress reporting,
        cancellation, timeout recovery, and optional user-defined objectives/anchors.
        """
        started_at = datetime.now(timezone.utc)
        deadline = time.monotonic() + total_timeout
        set_run_context(repo_id, deadline=deadline, cancel_event=cancel_event, include_llm=include_llm)
        try:
            return self._run_impl(
                repo_id=repo_id,
                started_at=started_at,
                deadline=deadline,
                objective=objective,
                anchors=anchors,
                cancel_event=cancel_event,
                run_id=run_id,
                include_llm=include_llm,
                total_timeout=total_timeout,
            )
        finally:
            clear_run_context(repo_id)

    def _run_impl(
        self,
        repo_id: str,
        started_at: datetime,
        deadline: float,
        objective: str | None,
        anchors: list[str] | None,
        cancel_event: threading.Event | None,
        run_id: str | None,
        include_llm: bool,
        total_timeout: float,
    ) -> dict:
        def _is_cancelled() -> bool:
            return bool(cancel_event and cancel_event.is_set())

        # ── PASS 1: Independent parallel execution ────────────────────────────
        logger.info(f"[Orchestrator] Pass 1 starting for repo {repo_id} (run_id={run_id})")
        base_results: dict[str, dict] = {}

        agent_classes = {
            "architecture":  ArchitectureAgent,
            "flow":          FlowAgent,
            "risk":          RiskAgent,
            "test":          TestAgent,
            "documentation": DocumentationAgent,
            "refactor":      RefactorAgent,
            "onboarding":    OnboardingAgent,
        }

        if _is_cancelled():
            return {
                "repo_id": repo_id,
                "run_id": run_id,
                "status": "cancelled",
                "objective": objective,
                "anchors": anchors or [],
                "agents": {},
                "agents_v2": {},
                "coordinator": {"summary": "Analysis cancelled before Pass 1.", "insights": [], "recommendations": [], "health_score": None, "health_label": None},
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }

        # Limit concurrency to 3 to prevent overwhelming CPU/Memory (which starves Ollama/Event Loop)
        v1_executor = ThreadPoolExecutor(max_workers=3)
        try:
            futures = {
                v1_executor.submit(_run_agent_isolated, name, cls, repo_id): name
                for name, cls in agent_classes.items()
            }
            
            done, not_done = wait(futures.keys(), timeout=min(_AGENT_TIMEOUT + 5, max(5.0, deadline - time.monotonic())))
            
            for future in done:
                name = futures[future]
                try:
                    base_results[name] = future.result()
                except Exception as e:
                    logger.error(f"Agent '{name}' pass 1 raised: {e}")
                    base_results[name] = {
                        "status": "error",
                        "error": sanitize_user_text(str(e), repo_id=repo_id),
                        "summary": f"{name} analysis failed.",
                    }
            
            for future in not_done:
                name = futures[future]
                logger.warning(f"Agent '{name}' timed out in pass 1")
                base_results[name] = {
                    "status": "timeout",
                    "error": f"Agent timed out after {_AGENT_TIMEOUT}s",
                    "summary": f"{name} analysis timed out.",
                }
        finally:
            v1_executor.shutdown(wait=False, cancel_futures=True)

        # Fill any missing results (just in case)
        for name in agent_classes:
            if name not in base_results:
                base_results[name] = {
                    "status": "error",
                    "error": "Agent did not complete",
                    "summary": f"{name} analysis did not complete.",
                }

        pass1_at = datetime.now(timezone.utc)
        pass1_ms = int((pass1_at - started_at).total_seconds() * 1000)
        logger.info(f"[Orchestrator] Pass 1 complete in {pass1_ms}ms for repo {repo_id}")

        # ── PASS 2: Collaborative refinement ─────────────────────────────────
        # Each agent receives the full base context from all other agents.
        # Refine is purely in-memory — no DB, no LLM, no parallelism needed.
        logger.info(f"[Orchestrator] Pass 2 (refinement) starting for repo {repo_id}")

        shared_context = {
            "architecture": base_results.get("architecture", {}),
            "flow":         base_results.get("flow", {}),
            "risk":         base_results.get("risk", {}),
            "test":         base_results.get("test", {}),
        }

        refined_results: dict[str, dict] = {}
        for name, cls in agent_classes.items():
            refined_results[name] = _run_refine(
                name, cls,
                base=base_results.get(name, {}),
                context={k: v for k, v in shared_context.items() if k != name},
            )

        pass2_at = datetime.now(timezone.utc)
        pass2_ms = int((pass2_at - pass1_at).total_seconds() * 1000)
        logger.info(f"[Orchestrator] Pass 2 complete in {pass2_ms}ms for repo {repo_id}")

        # ── COORDINATOR: Synthesize refined outputs ───────────────────────────
        try:
            coordinator_result = self.coordinator.run(
                repo_id,
                refined_results.get("architecture", base_results.get("architecture", {})),
                refined_results.get("flow",         base_results.get("flow", {})),
                refined_results.get("risk",         base_results.get("risk", {})),
                refined_results.get("test",         base_results.get("test", {})),
            )
        except Exception as e:
            logger.error(f"Coordinator failed: {e}", exc_info=True)
            coordinator_result = {
                "summary": "Coordinator analysis failed.",
                "insights": [],
                "recommendations": [],
                "cross_agent_insights": [],
                "narrative_verdict": "Analysis failed — please re-run.",
                "health_score": None,
                "health_label": None,
                "llm_used": False,
                "llm_model": None,
                "error": str(e),
            }

        # ── PASS 3: Agent Debate ──────────────────────────────────────────────
        # Agents challenge each other's conclusions.
        # Coordinator resolves conflicts and may downgrade confidence.
        # Purely deterministic — no LLM, no DB.
        debate_log = _run_agent_debate(refined_results, coordinator_result)
        if debate_log.get("confidence_downgraded"):
            # Apply debate outcome to coordinator result
            if coordinator_result.get("health_score") is not None:
                coordinator_result["health_score"] = max(
                    10,
                    coordinator_result["health_score"] - debate_log["downgrade_amount"]
                )
            coordinator_result["debate_resolution"] = debate_log["resolution"]
        coordinator_result["debate_log"] = debate_log

        # ── Confidence Evolution ──────────────────────────────────────────────
        # Track before/after if a previous result exists for this repo
        evolution = _compute_confidence_evolution(repo_id, coordinator_result)

        # ── PASS V2: Run 8 specialized agents in parallel ─────────────────────
        logger.info(f"[Orchestrator] V2 Pass starting for repo {repo_id}")
        v2_pass_start = datetime.now(timezone.utc)

        v2_agent_classes = {
            "repository":   RepositoryIntelligenceAgent,
            "architecture": ArchitectureAgentV2,
            "dependency":   DependencyAgentV2,
            "workflow":     WorkflowAgentV2,
            "reliability":  ReliabilityAgent,
            "security":     SecurityAgent,
            "performance":  PerformanceAgent,
            "quality":      QualityAgent,
        }

        v2_results: dict[str, dict] = {}
        from app.db.models.agent_result import AgentResult

        v2_executor = ThreadPoolExecutor(max_workers=4)
        cancelled_mid_run = False
        try:
            v2_futures = {
                v2_executor.submit(_run_agent_isolated, name, cls, repo_id): name
                for name, cls in v2_agent_classes.items()
            }
            
            total_v2 = len(v2_agent_classes)
            completed_v2 = 0
            failed_v2 = 0
            running_agents = list(v2_agent_classes.keys())
            
            def _update_progress():
                try:
                    record = self.db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
                    if record and record.status == "running":
                        record.result_json = json.dumps({
                            "run_id": run_id,
                            "objective": objective,
                            "anchors": anchors or [],
                            "started_at": started_at.isoformat(),
                            "progress": {
                                "total_agents": total_v2,
                                "completed_agents": completed_v2,
                                "failed_agents": failed_v2,
                                "running_agents": running_agents,
                            },
                        })
                        self.db.commit()
                except Exception as e:
                    logger.debug(f"Failed to update progress: {e}")
                    self.db.rollback()

            _update_progress()

            pending = set(v2_futures.keys())
            while pending:
                if _is_cancelled():
                    cancelled_mid_run = True
                    break
                if time.monotonic() >= deadline:
                    break
                
                done, pending = wait(pending, timeout=1.0)
                
                for future in done:
                    name = v2_futures[future]
                    if name in running_agents:
                        running_agents.remove(name)
                    try:
                        res = future.result()
                        v2_results[name] = res
                        if res.get("status") in ("error", "timeout", "cancelled"):
                            failed_v2 += 1
                        else:
                            completed_v2 += 1
                    except Exception as e:
                        logger.error(f"V2 agent '{name}' raised: {e}")
                        v2_results[name] = {
                            "status": "error",
                            "error": sanitize_user_text(str(e), repo_id=repo_id),
                            "findings": [],
                            "agent": name,
                        }
                        failed_v2 += 1
                
                if done:
                    _update_progress()
            
            # Handle any remaining futures honestly
            for future in pending:
                name = v2_futures[future]
                if cancelled_mid_run:
                    v2_results[name] = {
                        "status": "cancelled",
                        "error": "Cancelled by user.",
                        "findings": [],
                        "agent": name,
                    }
                else:
                    logger.warning(f"V2 agent '{name}' timed out after {int(total_timeout)}s budget")
                    v2_results[name] = {
                        "status": "timeout",
                        "error": f"Agent timed out after {int(total_timeout)}s budget",
                        "findings": [],
                        "agent": name,
                    }
                failed_v2 += 1
                if name in running_agents:
                    running_agents.remove(name)

            _update_progress()

        finally:
            v2_executor.shutdown(wait=False, cancel_futures=True)

        # Fill any missing
        for name in v2_agent_classes:
            if name not in v2_results:
                v2_results[name] = {"status": "error", "findings": [], "agent": name}

        # Run deterministic user-defined objective/anchor analyzer if requested
        objective_analysis = self._analyze_objective(repo_id, objective, anchors)
        if objective_analysis is not None:
            v2_results["objective"] = objective_analysis

        v2_pass_ms = int((datetime.now(timezone.utc) - v2_pass_start).total_seconds() * 1000)
        logger.info(f"[Orchestrator] V2 Pass complete in {v2_pass_ms}ms for repo {repo_id}")

        # ── CRITIC: Verify all V2 findings ────────────────────────────────────
        critic_start = datetime.now(timezone.utc)
        critic_result = {"status": "skipped", "verified_count": 0}
        try:
            critic = CriticAgent()
            # Collect all Finding objects from V2 results
            # V2 agents return serialized dicts — we need to rebuild Finding objects for critic
            # For now, critic works on the serialized dicts and adds verification metadata
            critic_db = SessionLocal()
            try:
                # Rebuild finding summaries from dicts for critic verification
                from app.agents.v2.evidence import Evidence as Ev, Finding as Fnd
                all_findings_for_critic: dict[str, list] = {}
                for agent_name, result in v2_results.items():
                    agent_findings_raw = result.get("findings", [])
                    rebuilt = []
                    for fd in agent_findings_raw:
                        if not isinstance(fd, dict):
                            continue
                        ev_list = []
                        for e in fd.get("evidence", []):
                            ev_list.append(Ev(
                                file=e.get("file", ""),
                                start_line=e.get("start_line", 0),
                                end_line=e.get("end_line", 0),
                                symbol=e.get("symbol"),
                                source_excerpt=e.get("source_excerpt"),
                                reason=e.get("reason", ""),
                            ))
                        try:
                            f_obj = Fnd(
                                agent=fd.get("agent", agent_name),
                                finding=fd.get("finding", ""),
                                severity=fd.get("severity", "low"),
                                evidence=ev_list,
                                impact=fd.get("impact", ""),
                                recommendation=fd.get("recommendation", ""),
                                tags=fd.get("tags", []),
                            )
                            f_obj.id = fd.get("id", f_obj.id)
                            rebuilt.append(f_obj)
                        except Exception:
                            pass
                    all_findings_for_critic[agent_name] = rebuilt

                critic_result = critic.verify(all_findings_for_critic, critic_db, repo_id)

                # Write verification status back into v2_results findings
                verified_ids: dict[str, str] = {}
                downgraded_ids: dict[str, str] = {}
                rejected_ids: dict[str, str] = {}
                for agent_name, flist in all_findings_for_critic.items():
                    for f_obj in flist:
                        if f_obj.verified == "VERIFIED":
                            verified_ids[f_obj.id] = f_obj.verification_note
                        elif f_obj.verified == "DOWNGRADED":
                            downgraded_ids[f_obj.id] = f_obj.verification_note
                        elif f_obj.verified == "REJECTED":
                            rejected_ids[f_obj.id] = f_obj.verification_note

                for agent_name, result in v2_results.items():
                    updated_findings = []
                    for fd in result.get("findings", []):
                        fid = fd.get("id", "")
                        if fid in verified_ids:
                            fd["verified"] = "verified"
                            fd["verification_note"] = verified_ids[fid]
                        elif fid in downgraded_ids:
                            fd["verified"] = "downgraded"
                            fd["verification_note"] = downgraded_ids[fid]
                            fd["confidence"] = max(10, fd.get("confidence", 50) - 20)
                        elif fid in rejected_ids:
                            fd["verified"] = "rejected"
                            fd["verification_note"] = rejected_ids[fid]
                        updated_findings.append(fd)
                    result["findings"] = updated_findings
            finally:
                critic_db.close()
        except Exception as e:
            logger.error(f"Critic pass failed: {e}", exc_info=True)
            critic_result = {"status": "error", "error": str(e), "verified_count": 0}

        critic_ms = int((datetime.now(timezone.utc) - critic_start).total_seconds() * 1000)

        # ── Build analysis_status for UI ─────────────────────────────────────
        def _agent_status(name: str) -> str:
            r = v2_results.get(name, {})
            return r.get("status", "error")

        analysis_status = {
            "repository_scan":      _agent_status("repository"),
            "dependency_graph":     _agent_status("dependency"),
            "workflow_analysis":    _agent_status("workflow"),
            "security_scan":        _agent_status("security"),
            "performance_scan":     _agent_status("performance"),
            "reliability_check":    _agent_status("reliability"),
            "quality_analysis":     _agent_status("quality"),
            "critic_verification":  critic_result.get("status", "error"),
            "llm_synthesis":        "completed" if coordinator_result.get("llm_used") else "degraded",
            "llm_model":            coordinator_result.get("llm_model"),
        }

        # ── Build honest overall status (never mark incomplete/timed-out as completed) ─
        v1_statuses = [r.get("status") for r in base_results.values()]
        v2_statuses = [r.get("status") for r in v2_results.values()]
        v2_ok = sum(1 for s in v2_statuses if s not in ("error", "timeout", "cancelled", "failed"))
        v2_timeout = sum(1 for s in v2_statuses if s == "timeout")
        has_any_issue = any(s in ("error", "timeout", "cancelled", "failed") for s in (v1_statuses + v2_statuses))

        if cancelled_mid_run:
            overall_status = "cancelled"
        elif v2_ok == 0 and v2_timeout > 0:
            overall_status = "timed_out"
        elif v2_ok == 0:
            overall_status = "failed"
        elif has_any_issue:
            overall_status = "partial"
        else:
            overall_status = "completed"

        # ── Build unified response (sanitized against internal paths/DSNs) ────
        completed_at = datetime.now(timezone.utc)
        total_ms = int((completed_at - started_at).total_seconds() * 1000)

        payload = {
            "repo_id": repo_id,
            "run_id": run_id,
            "status": overall_status,
            "objective": objective,
            "anchors": anchors or [],
            "objective_analysis": objective_analysis,
            "started_at": started_at.isoformat(),
            # ── Legacy fields (backward-compatible) ──────────────────────────
            "agents": base_results,
            "refined_agents": refined_results,
            "coordinator": coordinator_result,
            "confidence_evolution": evolution,
            # ── V2 fields ─────────────────────────────────────────────────────
            "agents_v2": v2_results,
            "critic": critic_result,
            "analysis_status": analysis_status,
            # ── Timing ───────────────────────────────────────────────────────
            "generated_at": completed_at.isoformat(),
            "duration_ms": total_ms,
            "timing": {
                "pass1_ms": pass1_ms,
                "pass2_ms": pass2_ms,
                "coordinator_ms": int((v2_pass_start - pass2_at).total_seconds() * 1000),
                "v2_agents_ms": v2_pass_ms,
                "critic_ms": critic_ms,
            },
        }
        return self._sanitize_evidence_and_text(repo_id, payload)
