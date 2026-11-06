import json
import logging
import re
from typing import Any

from app.llm.providers import get_chat_provider
from app.agents.v2.evidence import Finding, Evidence

logger = logging.getLogger(__name__)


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
    if not provider:
        logger.info(f"[{agent_name}] No LLM provider available. Using {len(fallback_findings or [])} fallback findings.")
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

    try:
        logger.info(f"[{agent_name}] Calling LLM for analysis...")
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context,
            json_mode=True,
            timeout=120.0,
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
                        file=e.get("file", ""),
                        start_line=e.get("start_line", 1),
                        end_line=e.get("end_line", 1),
                        symbol=e.get("symbol"),
                        source_excerpt=e.get("source_excerpt", ""),
                        reason=e.get("reason", ""),
                    )
                )

            findings.append(
                Finding(
                    agent=agent_name,
                    finding=f.get("finding", "Unknown Issue"),
                    severity=f.get("severity", "low"),
                    evidence=evidence_objs,
                    impact=f.get("impact", ""),
                    recommendation=f.get("recommendation", ""),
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


def ask_llm_for_json(
    agent_name: str,
    system_prompt: str,
    data_context: str,
    fallback: dict | None = None,
) -> dict:
    """
    Calls the configured LLM provider and expects an arbitrary JSON dictionary back.
    Falls back to `fallback` if the LLM call fails or returns empty.
    """
    provider = get_chat_provider()
    if not provider:
        logger.info(f"[{agent_name}] No LLM provider available. Returning fallback dict.")
        return fallback or {}

    full_system_prompt = f"{system_prompt}\n\nYou must return your output as a valid JSON object. Do not wrap it in markdown blocks."

    try:
        logger.info(f"[{agent_name}] Calling LLM for JSON analysis...")
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context,
            json_mode=True,
            timeout=120.0,
        )

        data = _clean_and_parse_json(response_text)
        if isinstance(data, dict) and data:
            return data
        return fallback or {}
    except Exception as e:
        logger.warning(f"[{agent_name}] LLM JSON synthesis failed ({e}). Using fallback dict.")
        return fallback or {}

