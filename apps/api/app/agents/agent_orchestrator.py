"""
AgentOrchestrator — Two-pass multi-agent collaboration system.

Pass 1: All deterministic agents run independently in parallel.
Pass 2: Each agent refines its output using shared context from all other agents.
Coordinator: Uses refined outputs for synthesis.

IMPORTANT: Each agent gets its own SQLAlchemy session (thread-safe).
Refine phase runs sequentially (fast, no DB access needed).
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError
from datetime import datetime, timezone

from sqlalchemy.orm import Session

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

    def run(self, repo_id: str) -> dict:
        """
        Run full two-pass multi-agent analysis.

        Pass 1: Independent parallel execution.
        Pass 2: Collaborative refinement using shared context.
        Coordinator: Synthesizes refined outputs.
        """
        started_at = datetime.now(timezone.utc)

        # ── PASS 1: Independent parallel execution ────────────────────────────
        logger.info(f"[Orchestrator] Pass 1 starting for repo {repo_id}")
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

        from concurrent.futures import wait

        # Limit concurrency to 3 to prevent overwhelming CPU/Memory (which starves Ollama/Event Loop)
        v1_executor = ThreadPoolExecutor(max_workers=3)
        try:
            futures = {
                v1_executor.submit(_run_agent_isolated, name, cls, repo_id): name
                for name, cls in agent_classes.items()
            }
            
            done, not_done = wait(futures.keys(), timeout=_AGENT_TIMEOUT + 5)
            
            for future in done:
                name = futures[future]
                try:
                    base_results[name] = future.result()
                except Exception as e:
                    logger.error(f"Agent '{name}' pass 1 raised: {e}")
                    base_results[name] = {
                        "status": "error",
                        "error": str(e),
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
            # wait=False prevents main thread from hanging if agent threads are stuck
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
        import json
        import time
        from app.db.models.agent_result import AgentResult

        v2_results: dict[str, dict] = {}
        v2_executor = ThreadPoolExecutor(max_workers=8)
        
        try:
            v2_futures = {
                v2_executor.submit(_run_agent_isolated, name, cls, repo_id): name
                for name, cls in v2_agent_classes.items()
            }
            
            total_v2 = len(v2_agent_classes)
            completed_v2 = 0
            failed_v2 = 0
            running_agents = list(v2_agent_classes.keys())
            start_time = time.time()
            
            def _update_progress():
                try:
                    record = self.db.query(AgentResult).filter(AgentResult.repository_id == repo_id).first()
                    if record and record.status == "running":
                        record.result_json = json.dumps({
                            "progress": {
                                "total_agents": total_v2,
                                "completed_agents": completed_v2,
                                "failed_agents": failed_v2,
                                "running_agents": running_agents
                            }
                        })
                        self.db.commit()
                except Exception as e:
                    logger.debug(f"Failed to update progress: {e}")
                    self.db.rollback()

            _update_progress()

            pending = set(v2_futures.keys())
            while pending:
                elapsed = time.time() - start_time
                if elapsed > 300:
                    break
                
                done, pending = wait(pending, timeout=1.0)
                
                for future in done:
                    name = v2_futures[future]
                    running_agents.remove(name)
                    try:
                        v2_results[name] = future.result()
                        completed_v2 += 1
                    except Exception as e:
                        logger.error(f"V2 agent '{name}' raised: {e}")
                        v2_results[name] = {
                            "status": "error",
                            "error": str(e),
                            "findings": [],
                            "agent": name,
                        }
                        failed_v2 += 1
                
                if done:
                    _update_progress()
            
            # Handle any remaining futures as timeouts
            for future in pending:
                name = v2_futures[future]
                logger.warning(f"V2 agent '{name}' timed out")
                v2_results[name] = {
                    "status": "timeout",
                    "error": "Agent timed out after 300s",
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

        # ── Build unified response ────────────────────────────────────────────
        completed_at = datetime.now(timezone.utc)
        total_ms = int((completed_at - started_at).total_seconds() * 1000)

        return {
            "repo_id": repo_id,
            "status": "completed",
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
