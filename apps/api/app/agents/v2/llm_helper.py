import json
import logging
import re
import threading
import time
from typing import Any

from app.llm.providers import get_chat_provider
from app.agents.v2.evidence import Finding, Evidence
from app.utils.path_utils import sanitize_repo_path, sanitize_user_text

logger = logging.getLogger(__name__)

# Serialize local LLM calls so concurrent agents do not pile up against single-worker Ollama
_LLM_SEMAPHORE = threading.Semaphore(1)
_CTX_LOCK = threading.Lock()
_RUN_CONTEXTS: dict[str, dict[str, Any]] = {}


def set_run_context(
    repo_id: str,
    *,
    deadline: float | None = None,
    cancel_event: threading.Event | None = None,
    include_llm: bool = True,
) -> None:
    with _CTX_LOCK:
        _RUN_CONTEXTS[repo_id] = {
            "deadline": deadline,
            "cancel_event": cancel_event,
            "include_llm": include_llm,
        }


def clear_run_context(repo_id: str) -> None:
    with _CTX_LOCK:
        _RUN_CONTEXTS.pop(repo_id, None)


def _get_run_context(repo_id: str | None) -> dict[str, Any]:
    if not repo_id:
        return {}
    with _CTX_LOCK:
        return dict(_RUN_CONTEXTS.get(repo_id, {}))


def _clean_and_parse_json(response_text: str) -> Any:
    """Safely extract and parse JSON from LLM response text."""
    text = response_text.strip()
    if not text:
        return None

    # Strip markdown code blocks
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Try finding the first '{' and matching '}'
        start_idx = text.find("{")
        end_idx = text.rfind("}")
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            try:
                return json.loads(text[start_idx : end_idx + 1])
            except Exception:
                pass
        raise


def ask_llm_for_findings(
    agent_name: str,
    system_prompt: str,
    data_context: str,
    repo_id: str,
    fallback_findings: list[Finding] | None = None,
) -> list[Finding]:
    """
    Calls the configured LLM provider to analyze the data context and extract findings.
    Parses the JSON response into a list of Finding objects.
    If the LLM is unavailable, times out, or returns 0 findings, falls back
    to fallback_findings to guarantee resilient, actionable outputs.
    """
    provider = get_chat_provider()
    ctx = _get_run_context(repo_id)
    if ctx.get("include_llm") is False:
        logger.info(f"[{agent_name}] LLM disabled for this run. Using {len(fallback_findings or [])} deterministic findings.")
        return fallback_findings or []
    cancel_event: threading.Event | None = ctx.get("cancel_event")
    if cancel_event and cancel_event.is_set():
        logger.info(f"[{agent_name}] Cancelled before LLM call.")
        return fallback_findings or []
    if not provider:
        logger.info(f"[{agent_name}] No LLM provider available. Using {len(fallback_findings or [])} fallback findings.")
        return fallback_findings or []

    deadline: float | None = ctx.get("deadline")
    if deadline is not None and (deadline - time.monotonic()) < 10.0:
        logger.info(f"[{agent_name}] Remaining budget too low for LLM. Using deterministic findings.")
        return fallback_findings or []

    # Instruct the LLM to output a precise JSON schema matching the Finding object
    full_system_prompt = f"""{system_prompt}

You must return your analysis as a JSON object containing a list of findings under the key "findings".
Each finding must conform exactly to this structure:
{{
  "findings": [
    {{
      "finding": "Short, clear title of the issue",
      "severity": "high",  // "high", "medium", or "low"
      "impact": "Detailed explanation of why this matters and its blast radius",
      "recommendation": "Actionable step to fix the issue",
      "tags": ["tag1", "tag2"],
      "evidence": [
        {{
          "file": "path/to/file.ext",
          "start_line": 1,
          "end_line": 10,
          "source_excerpt": "The specific code or context that proves the claim",
          "reason": "Why this specific file/line is evidence for the finding"
        }}
      ]
    }}
  ]
}}
IMPORTANT: Do not return anything outside of the JSON object. Do not wrap in markdown blocks like ```json.
"""

    wait_budget = 6.0
    if deadline is not None:
        wait_budget = max(0.0, min(wait_budget, deadline - time.monotonic() - 10.0))
    acquired = _LLM_SEMAPHORE.acquire(timeout=wait_budget)
    if not acquired:
        logger.info(f"[{agent_name}] LLM slot busy (avoiding queue timeout). Using deterministic findings.")
        return fallback_findings or []

    try:
        if cancel_event and cancel_event.is_set():
            return fallback_findings or []
        call_timeout = 25.0
        if deadline is not None:
            call_timeout = min(call_timeout, max(5.0, deadline - time.monotonic() - 2.0))
        logger.info(f"[{agent_name}] Calling LLM for analysis (timeout={call_timeout:.1f}s)...")
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context[:14000],
            json_mode=True,
            timeout=call_timeout,
        )

        data = _clean_and_parse_json(response_text)
        if not isinstance(data, dict):
            if fallback_findings:
                logger.info(f"[{agent_name}] LLM returned non-dict. Using {len(fallback_findings)} fallback findings.")
                return fallback_findings
            return []

        findings_data = data.get("findings", [])
        if not findings_data and fallback_findings:
            logger.info(f"[{agent_name}] LLM returned 0 findings. Using {len(fallback_findings)} fallback findings.")
            return fallback_findings

        findings = []
        for f in findings_data:
            if not isinstance(f, dict):
                continue
            evidence_objs = []
            for e in f.get("evidence", []):
                if not isinstance(e, dict):
                    continue
                evidence_objs.append(
                    Evidence(
                        file=sanitize_repo_path(str(e.get("file", "")), repo_id=repo_id),
                        start_line=int(e.get("start_line") or 1),
                        end_line=int(e.get("end_line") or 1),
                        symbol=e.get("symbol"),
                        source_excerpt=sanitize_user_text(str(e.get("source_excerpt", "")), repo_id=repo_id),
                        reason=sanitize_user_text(str(e.get("reason", "")), repo_id=repo_id),
                    )
                )

            findings.append(
                Finding(
                    agent=agent_name,
                    finding=sanitize_user_text(str(f.get("finding", "Unknown Issue")), repo_id=repo_id),
                    severity=f.get("severity", "low"),
                    evidence=evidence_objs,
                    impact=sanitize_user_text(str(f.get("impact", "")), repo_id=repo_id),
                    recommendation=sanitize_user_text(str(f.get("recommendation", "")), repo_id=repo_id),
                    tags=f.get("tags", []),
                )
            )

        logger.info(f"[{agent_name}] LLM returned {len(findings)} findings.")
        if not findings and fallback_findings:
            return fallback_findings
        return findings
    except Exception as e:
        logger.warning(f"[{agent_name}] LLM synthesis failed ({e}). Falling back to deterministic findings.")
        return fallback_findings or []
    finally:
        _LLM_SEMAPHORE.release()


def ask_llm_for_json(
    agent_name: str,
    system_prompt: str,
    data_context: str,
    fallback: dict | None = None,
    *,
    repo_id: str | None = None,
) -> dict:
    """
    Calls the configured LLM provider and expects an arbitrary JSON dictionary back.
    Falls back to `fallback` if LLM is disabled, cancelled, out of budget, fails, or returns empty.
    """
    ctx = _get_run_context(repo_id)
    if ctx.get("include_llm") is False:
        logger.info(f"[{agent_name}] LLM disabled for this run. Returning fallback dict.")
        return fallback or {}
    cancel_event: threading.Event | None = ctx.get("cancel_event")
    if cancel_event and cancel_event.is_set():
        logger.info(f"[{agent_name}] Cancelled before LLM JSON call.")
        return fallback or {}
    deadline: float | None = ctx.get("deadline")
    if deadline is not None and (deadline - time.monotonic()) < 10.0:
        logger.info(f"[{agent_name}] Remaining budget too low for LLM JSON call.")
        return fallback or {}

    provider = get_chat_provider()
    if not provider:
        logger.info(f"[{agent_name}] No LLM provider available. Returning fallback dict.")
        return fallback or {}

    full_system_prompt = f"{system_prompt}\n\nYou must return your output as a valid JSON object. Do not wrap it in markdown blocks."

    wait_budget = 6.0
    if deadline is not None:
        wait_budget = max(0.0, min(wait_budget, deadline - time.monotonic() - 10.0))
    acquired = _LLM_SEMAPHORE.acquire(timeout=wait_budget)
    if not acquired:
        logger.info(f"[{agent_name}] LLM slot busy. Returning fallback dict.")
        return fallback or {}

    try:
        if cancel_event and cancel_event.is_set():
            return fallback or {}
        call_timeout = 25.0
        if deadline is not None:
            call_timeout = min(call_timeout, max(5.0, deadline - time.monotonic() - 2.0))
        logger.info(f"[{agent_name}] Calling LLM for JSON analysis (timeout={call_timeout:.1f}s)...")
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context[:14000],
            json_mode=True,
            timeout=call_timeout,
        )

        data = _clean_and_parse_json(response_text)
        if isinstance(data, dict) and data:
            return data
        return fallback or {}
    except Exception as e:
        logger.warning(f"[{agent_name}] LLM JSON synthesis failed ({e}). Using fallback dict.")
        return fallback or {}
    finally:
        _LLM_SEMAPHORE.release()

