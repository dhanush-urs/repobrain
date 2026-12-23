"""
CoordinatorAgent — LLM-powered (Gemini only, with deterministic fallback).

Receives outputs from all specialized agents and synthesizes:
  - Overall repository summary
  - Cross-agent insights
  - Prioritized recommendations

Falls back to deterministic synthesis if LLM is unavailable.
"""
from __future__ import annotations

import json
import logging

from app.llm.providers import get_chat_provider

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a senior software architect analyzing a repository.
You have received structured analysis from four specialized agents:
- Architecture Agent: module structure, layers, languages
- Flow Agent: execution paths, entrypoints, workflows
- Risk Agent: high-risk files, complexity hotspots
- Test Agent: test coverage gaps, weak areas

Your task: synthesize these findings into a concise, actionable report.

Rules:
- Be specific and grounded in the agent data provided
- Do NOT invent features or files not mentioned in the data
- Keep insights concise (1-2 sentences each)
- Prioritize the most impactful recommendations
- Output valid JSON only — no markdown, no extra text

Output format:
{
  "summary": "2-3 sentence overall assessment",
  "insights": [
    "Specific insight grounded in agent data",
    "Another insight",
    "..."
  ],
  "recommendations": [
    "Specific actionable recommendation",
    "Another recommendation",
    "..."
  ],
  "health_score": 0-100,
  "health_label": "excellent|good|fair|needs_attention"
}"""


def _build_user_prompt(arch: dict, flow: dict, risk: dict, test: dict) -> str:
    """Build a concise prompt from agent outputs (uses refined data when available)."""
    parts = []

    # Architecture summary
    parts.append("=== ARCHITECTURE AGENT ===")
    parts.append(f"Repo: {arch.get('repo_name', 'unknown')}")
    parts.append(f"Files: {arch.get('total_files', 0)}, Language: {arch.get('primary_language', 'unknown')}")
    parts.append(f"Frameworks: {arch.get('detected_frameworks', 'none')}")
    layers = arch.get("layers", [])
    if layers:
        layer_str = ", ".join(f"{l['name']}({l['file_count']})" for l in layers[:5])
        parts.append(f"Layers: {layer_str}")
    critical_modules = arch.get("critical_modules", [])
    if critical_modules:
        parts.append(f"Critical modules (workflow+risk): {', '.join(m['name'] for m in critical_modules[:3])}")
    elif arch.get("modules"):
        parts.append(f"Top modules: {', '.join(m['name'] for m in arch['modules'][:5])}")
    for note in arch.get("collaboration_notes", []):
        parts.append(f"Cross-agent: {note}")

    # Flow summary
    parts.append("\n=== FLOW AGENT ===")
    entrypoints = flow.get("entrypoints", [])
    if entrypoints:
        ep = entrypoints[0]
        parts.append(f"Primary entrypoint: {ep['name']} ({int(ep['confidence']*100)}% confidence)")
    workflows = flow.get("workflows", [])
    if workflows:
        w = workflows[0]
        parts.append(f"Main workflow: {w['explanation'][:100]}")
        if w.get("risk_label"):
            parts.append(f"Workflow risk: {w['risk_label']} (score: {w.get('workflow_risk_score', 0)})")
    parts.append(f"Connectivity: {flow.get('files_with_edges', 0)}/{flow.get('total_source_files', 0)} files connected")
    for note in flow.get("collaboration_notes", []):
        parts.append(f"Cross-agent: {note}")

    # Risk summary
    parts.append("\n=== RISK AGENT ===")
    parts.append(f"Overall risk: {risk.get('overall_risk', 'unknown')}")
    dist = risk.get("risk_distribution", {})
    parts.append(f"Distribution: {dist.get('high', 0)} high, {dist.get('medium', 0)} medium, {dist.get('low', 0)} low")
    compound = risk.get("compound_risks", [])
    if compound:
        parts.append(f"Compound risks (critical path + untested): {', '.join(r['name'] for r in compound[:3])}")
    elif risk.get("top_risks"):
        risk_str = ", ".join(f"{r['name']}({r['risk_score']})" for r in risk["top_risks"][:3])
        parts.append(f"Top risks: {risk_str}")
    for note in risk.get("collaboration_notes", []):
        parts.append(f"Cross-agent: {note}")

    # Test summary
    parts.append("\n=== TEST AGENT ===")
    parts.append(f"Test ratio: {int(test.get('test_ratio', 0)*100)}% ({test.get('total_test_files', 0)} test files)")
    parts.append(f"Critical untested (on workflow + high risk): {test.get('critical_untested_count', test.get('untested_count', 0))}")
    for note in test.get("collaboration_notes", []):
        parts.append(f"Cross-agent: {note}")
    suggestions = test.get("suggestions", [])
    if suggestions:
        parts.append(f"Top suggestion: {suggestions[0]}")

    return "\n".join(parts)


def _deterministic_synthesis(arch: dict, flow: dict, risk: dict, test: dict) -> dict:
    """
    Fallback synthesis when LLM is unavailable.
    Produces structured output from agent data without any LLM call.
    """
    insights = []
    recommendations = []

    # Architecture insights
    primary_lang = arch.get("primary_language", "unknown")
    total_files = arch.get("total_files", 0)
    layers = arch.get("layers", [])
    layer_names = [l["name"] for l in layers if l["name"] not in ("test", "other")]

    if layer_names:
        insights.append(
            f"The codebase is structured with {len(layer_names)} architectural layers: "
            f"{', '.join(layer_names[:3])}."
        )

    # Flow insights
    entrypoints = flow.get("entrypoints", [])
    confidence_basis = flow.get("confidence_basis", "unknown")
    if entrypoints:
        ep = entrypoints[0]
        insights.append(
            f"Primary entrypoint is {ep['name']} with {int(ep['confidence']*100)}% confidence. "
            f"Flow analysis is {confidence_basis}-based."
        )

    connectivity = flow.get("connectivity_ratio", 0)
    if connectivity < 0.3:
        insights.append(
            f"Low graph connectivity ({int(connectivity*100)}%) — many files are isolated. "
            "Re-indexing may improve analysis quality."
        )
        recommendations.append("Re-index the repository to improve dependency graph coverage.")

    # Risk insights
    overall_risk = risk.get("overall_risk", "low")
    top_risks = risk.get("top_risks", [])
    if overall_risk == "high":
        insights.append(
            f"High overall risk profile with {risk.get('risk_distribution', {}).get('high', 0)} "
            "high-risk files requiring attention."
        )
    if top_risks:
        top = top_risks[0]
        insights.append(
            f"Highest risk file: {top['name']} (score: {top['risk_score']}) — "
            f"{top['reasons'][0] if top['reasons'] else 'elevated metrics'}."
        )
        recommendations.append(
            f"Refactor {top['name']} to reduce complexity and dependency coupling."
        )

    # Test insights
    test_ratio = test.get("test_ratio", 0)
    untested = test.get("untested_count", 0)
    weak_areas = test.get("weak_areas", [])

    if test_ratio < 0.1:
        insights.append(f"Very low test coverage ({int(test_ratio*100)}%) — significant quality risk.")
        recommendations.append("Establish a testing framework and add baseline test coverage.")
    elif test_ratio < 0.25:
        insights.append(f"Test coverage is {int(test_ratio*100)}% — below recommended threshold.")

    if weak_areas:
        high_priority = [w for w in weak_areas if w["priority"] == "high"]
        if high_priority:
            recommendations.append(
                f"Add tests for {high_priority[0]['area'].replace('_', ' ')} layer — "
                f"{high_priority[0]['high_risk_untested']} high-risk files are untested."
            )

    # Cross-agent collaboration insights (from refinement pass)
    for agent_data in (arch, flow, risk, test):
        for note in agent_data.get("collaboration_notes", []):
            if note not in insights:
                insights.append(note)
                if len(insights) >= 5:
                    break
        if len(insights) >= 5:
            break

    # Compound risk recommendation (highest priority)
    compound = risk.get("compound_risks", [])
    if compound:
        names = ", ".join(r["name"] for r in compound[:2])
        recommendations.insert(0,
            f"Address compound-risk files immediately: {names} — "
            "these are on critical execution paths, high-risk, and untested."
        )

    if not recommendations:
        if test_ratio < 0.5:
            recommendations.append("Increase automated test coverage across core application workflows.")
        else:
            recommendations.append("Maintain code quality and monitor dependency blast radius.")

    if not insights:
        insights.append(f"Repository consists of {total_files} files with {primary_lang} as the primary language.")

    # Health score — explicit weighted formula for transparency
    # Weights: architecture 30%, testing 20%, connectivity 20%, risk 15%, flow_confidence 15%
    HEALTH_WEIGHTS = {
        "architecture": 0.30,
        "testing": 0.20,
        "connectivity": 0.20,
        "risk": 0.15,
        "flow_confidence": 0.15,
    }

    # Raw component scores (0-100)
    # Architecture: more layers = better structure
    arch_raw = min(100, len(layer_names) * 20 + 40) if layer_names else 40
    # Testing: test_ratio converted to 0-100 (cap at 40% ratio = 100)
    test_raw = min(100, int(test_ratio * 250))
    # Connectivity: files connected in dep graph (0-100)
    connect_raw = min(100, int(connectivity * 150))
    # Risk: inverted (high risk = low score)
    risk_raw = 30 if overall_risk == "high" else 60 if overall_risk == "medium" else 85
    # Flow confidence basis penalty
    if confidence_basis in ("import", "inferred", "no_edges"):
        flow_raw = 30
    elif confidence_basis in ("call_graph", "semantic"):
        flow_raw = 85
    else:
        flow_raw = 55

    # Weighted health score
    score = int(
        arch_raw * HEALTH_WEIGHTS["architecture"]
        + test_raw * HEALTH_WEIGHTS["testing"]
        + connect_raw * HEALTH_WEIGHTS["connectivity"]
        + risk_raw * HEALTH_WEIGHTS["risk"]
        + flow_raw * HEALTH_WEIGHTS["flow_confidence"]
    )

    # Penalty for zero test coverage — must be visible in score
    if test_ratio < 0.01:
        score = max(10, score - 20)
        insights.append("Zero test coverage detected — system reliability cannot be verified.")

    score = max(10, min(100, score))

    health_formula = {
        "architecture": round(arch_raw * HEALTH_WEIGHTS["architecture"], 1),
        "testing": round(test_raw * HEALTH_WEIGHTS["testing"], 1),
        "connectivity": round(connect_raw * HEALTH_WEIGHTS["connectivity"], 1),
        "risk": round(risk_raw * HEALTH_WEIGHTS["risk"], 1),
        "flow_confidence": round(flow_raw * HEALTH_WEIGHTS["flow_confidence"], 1),
    }

    if score >= 80:
        health_label = "excellent"
    elif score >= 65:
        health_label = "good"
    elif score >= 45:
        health_label = "fair"
    else:
        health_label = "needs_attention"

    summary = (
        f"{arch.get('repo_name', 'This repository')} is a {primary_lang} project with "
        f"{total_files} files. "
        f"Risk profile: {overall_risk}. "
        f"Test coverage: {int(test_ratio*100)}%. "
        f"Health score: {score}/100 ({health_label})."
    )

    return {
        "summary": summary,
        "insights": insights[:5],
        "recommendations": recommendations[:5],
        "health_score": score,
        "health_label": health_label,
        "health_formula": health_formula,
        "llm_used": False,
        "llm_model": None,
    }


class CoordinatorAgent:
    """LLM-powered coordinator agent (with deterministic fallback)."""

    # ── Cross-agent insight builder (deterministic, always runs) ─────────────

    def _build_cross_agent_insights(self, refined: dict) -> list[str]:
        """
        Derive cross-agent insights by reading all four refined agent outputs.
        Purely deterministic — no LLM, no DB, never raises.
        Returns at most 5 short, assertive sentences.
        """
        insights: list[str] = []
        try:
            flow = refined.get("flow", {})
            risk = refined.get("risk", {})
            test = refined.get("test", {})
            arch = refined.get("architecture", {})

            # 1. Critical-path risk files
            for r in risk.get("top_risks", [])[:10]:
                if r.get("is_on_critical_path") and r.get("risk_level") in ("high", "medium"):
                    insights.append(
                        f"{r.get('name', r.get('path','?').split('/')[-1])} is on the "
                        f"execution path with {r['risk_level']} risk "
                        f"(score: {r.get('risk_score', 0)})."
                    )
                    if len(insights) >= 2:
                        break

            # 2. Untested critical workflow files
            critical_untested = test.get("critical_untested_count", 0)
            if critical_untested > 0:
                insights.append(
                    f"{critical_untested} critical workflow file(s) lack test coverage — "
                    "failures here are undetectable before production."
                )

            # 3. Flow confidence signal
            confidence = flow.get("confidence", 0)
            basis = flow.get("confidence_basis", "unknown")
            if isinstance(confidence, float) and confidence < 0.7:
                pct = int(confidence * 100)
                insights.append(
                    f"Flow confidence is {pct}% ({basis.replace('_', ' ')}) — "
                    "limited runtime visibility into execution paths."
                )
            elif isinstance(confidence, (int, float)) and confidence >= 0.85:
                insights.append(
                    f"Execution flow is well-understood ({int(confidence*100)}% confidence, "
                    f"{basis.replace('_', ' ')}-based)."
                )

            # 4. Architecture risk concentration
            risky_layers = [
                l for l in arch.get("layers", [])
                if l.get("risky_file_count", 0) > 0
            ]
            if risky_layers:
                layer_names = ", ".join(l["name"] for l in risky_layers[:3])
                total_risky = sum(l.get("risky_file_count", 0) for l in risky_layers)
                insights.append(
                    f"Risk is concentrated in {len(risky_layers)} architectural layer(s) "
                    f"({layer_names}) — {total_risky} risky file(s) total."
                )

            # 5. Compound risk summary
            compound = risk.get("compound_risks", [])
            if compound:
                names = ", ".join(r.get("name", "?") for r in compound[:2])
                insights.append(
                    f"{len(compound)} file(s) carry compound risk — on critical paths, "
                    f"high complexity, and untested: {names}."
                )

        except Exception as e:
            logger.warning(f"_build_cross_agent_insights failed: {e}")

        # Always return at least one insight
        if not insights:
            insights.append("No critical cross-agent signals detected — system appears stable.")

        return insights[:5]

    # ── Narrative verdict builder (deterministic, always runs) ───────────────

    def _build_narrative_verdict(self, refined: dict) -> str:
        """
        Build a single human-readable paragraph describing the repository's
        overall state. Reads all four refined agent outputs.
        Purely deterministic — no LLM, no DB, never raises.
        """
        try:
            flow = refined.get("flow", {})
            risk = refined.get("risk", {})
            test = refined.get("test", {})
            arch = refined.get("architecture", {})

            repo_name = arch.get("repo_name", "This repository")
            primary_lang = arch.get("primary_language", "unknown")
            total_files = arch.get("total_files", 0)
            layer_names = [
                l["name"] for l in arch.get("layers", [])
                if l["name"] not in ("test", "other")
            ]

            confidence = flow.get("confidence", 0)
            confidence_pct = int(confidence * 100) if isinstance(confidence, float) else int(confidence)
            basis = flow.get("confidence_basis", "unknown").replace("_", " ")
            entrypoints = flow.get("entrypoints", [])
            ep_name = entrypoints[0]["name"] if entrypoints else None

            overall_risk = risk.get("overall_risk", "low")
            high_risks = len([r for r in risk.get("top_risks", []) if r.get("risk_level") == "high"])
            compound = risk.get("compound_risks", [])

            test_ratio = test.get("test_ratio", 0)
            test_files = test.get("total_test_files", 0)
            critical_untested = test.get("critical_untested_count", 0)

            sentences: list[str] = []

            # Opening: what the system is
            if layer_names:
                sentences.append(
                    f"{repo_name} is a {primary_lang} project with {total_files} files "
                    f"organized across {len(layer_names)} architectural layers "
                    f"({', '.join(layer_names[:3])})."
                )
            else:
                sentences.append(
                    f"{repo_name} is a {primary_lang} project with {total_files} files."
                )

            # Execution flow
            if ep_name and confidence_pct >= 70:
                sentences.append(
                    f"Execution begins at {ep_name} and the flow is traceable "
                    f"with {confidence_pct}% confidence ({basis})."
                )
            elif ep_name:
                sentences.append(
                    f"Execution begins at {ep_name}, though flow tracing has limited "
                    f"certainty ({confidence_pct}%, {basis}) — re-indexing may help."
                )
            else:
                sentences.append(
                    "No clear entrypoint was detected — the execution flow is unclear."
                )

            # Risk posture
            if compound:
                sentences.append(
                    f"{len(compound)} file(s) carry compound risk: they sit on critical "
                    f"execution paths, have high complexity, and lack test coverage."
                )
            elif high_risks > 0:
                sentences.append(
                    f"{high_risks} high-risk file(s) affect core workflows and "
                    "should be refactored or tested before production."
                )
            elif overall_risk == "low":
                sentences.append(
                    "The overall risk profile is low — no critical hotspots detected."
                )

            # Test coverage
            if test_files == 0:
                sentences.append(
                    "No test files were found — the codebase has zero automated test coverage."
                )
            elif test_ratio < 0.1:
                sentences.append(
                    f"Test coverage is critically low ({int(test_ratio*100)}%) — "
                    "most of the codebase is unverified."
                )
            elif critical_untested > 0:
                sentences.append(
                    f"{critical_untested} file(s) on critical paths are untested, "
                    "creating blind spots in the most important workflows."
                )
            else:
                sentences.append(
                    f"Test coverage is {int(test_ratio*100)}% with {test_files} test file(s) present."
                )

            # Closing verdict
            is_stable = (
                overall_risk in ("low", "medium")
                and test_ratio >= 0.15
                and confidence_pct >= 60
                and not compound
            )
            if is_stable:
                sentences.append(
                    "Overall, the system follows a clear and predictable structure "
                    "and appears suitable for continued development."
                )
            else:
                sentences.append(
                    "Overall, the system is functional but has gaps in test coverage "
                    "and risk management that should be addressed before production."
                )

            return " ".join(sentences)

        except Exception as e:
            logger.warning(f"_build_narrative_verdict failed: {e}")
            return "Repository analysis complete. Review individual agent outputs for details."

    # ── Main entry point ──────────────────────────────────────────────────────

    def run(self, repo_id: str, arch: dict, flow: dict, risk: dict, test: dict) -> dict:
        try:
            return self._coordinate(repo_id, arch, flow, risk, test)
        except Exception as e:
            logger.error(f"CoordinatorAgent failed for repo {repo_id}: {e}", exc_info=True)
            try:
                return _deterministic_synthesis(arch, flow, risk, test)
            except Exception:
                return {
                    "summary": "Coordinator analysis failed.",
                    "insights": [],
                    "recommendations": [],
                    "cross_agent_insights": [],
                    "narrative_verdict": "Analysis failed — please re-run.",
                    "health_score": 50,
                    "health_label": "fair",
                    "llm_used": False,
                    "llm_model": None,
                    "error": str(e),
                }

    def _coordinate(self, repo_id: str, arch: dict, flow: dict, risk: dict, test: dict) -> dict:
        refined = {"architecture": arch, "flow": flow, "risk": risk, "test": test}

        # Always build cross-agent insights and narrative verdict (deterministic)
        cross_insights = self._build_cross_agent_insights(refined)
        narrative = self._build_narrative_verdict(refined)

        # Respect run context (include_llm=False, cancel_event, deadline)
        from app.agents.v2.llm_helper import _get_run_context
        import time as _time
        ctx = _get_run_context(repo_id)
        cancel_ev = ctx.get("cancel_event")
        deadline = ctx.get("deadline")
        llm_allowed = ctx.get("include_llm") is not False and not (cancel_ev and cancel_ev.is_set())
        if deadline is not None and (deadline - _time.monotonic()) < 8.0:
            llm_allowed = False

        # Try LLM for summary/insights/recommendations
        provider = get_chat_provider() if llm_allowed else None
        if provider is not None:
            try:
                user_prompt = _build_user_prompt(arch, flow, risk, test)
                call_timeout = 25.0
                if deadline is not None:
                    call_timeout = min(call_timeout, max(5.0, deadline - _time.monotonic() - 2.0))
                raw = provider.answer(_SYSTEM_PROMPT, user_prompt, timeout=call_timeout)
                raw = raw.strip()
                if raw.startswith("```"):
                    lines = raw.split("\n")
                    raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

                result = json.loads(raw)
                required = ["summary", "insights", "recommendations", "health_score", "health_label"]
                for field in required:
                    if field not in result:
                        raise ValueError(f"Missing field: {field}")

                result["llm_used"] = True
                result["llm_model"] = provider.model_name
                result["cross_agent_insights"] = cross_insights
                result["narrative_verdict"] = narrative
                logger.info(f"CoordinatorAgent used LLM ({provider.model_name}) for repo {repo_id}")
                return result

            except json.JSONDecodeError as e:
                logger.warning(f"CoordinatorAgent LLM returned invalid JSON: {e}. Using deterministic fallback.")
            except Exception as e:
                logger.warning(f"CoordinatorAgent LLM call failed: {e}. Using deterministic fallback.")

        # Deterministic fallback — includes cross_agent_insights + narrative_verdict
        logger.info(f"CoordinatorAgent using deterministic synthesis for repo {repo_id}")
        result = _deterministic_synthesis(arch, flow, risk, test)
        result["cross_agent_insights"] = cross_insights
        result["narrative_verdict"] = narrative
        return result
