import json
import logging
from typing import Any

from app.llm.providers import get_chat_provider
from app.agents.v2.evidence import Finding, Evidence

logger = logging.getLogger(__name__)

def ask_llm_for_findings(agent_name: str, system_prompt: str, data_context: str, repo_id: str) -> list[Finding]:
    """
    Calls the configured LLM provider to analyze the data context and extract findings.
    Parses the JSON response into a list of Finding objects.
    """
    provider = get_chat_provider()
    if not provider:
        logger.warning(f"[{agent_name}] No LLM provider available. Returning empty findings.")
        return []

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
        # We enforce JSON mode if the provider supports it
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context,
            json_mode=True,
            timeout=120.0
        )
        
        # Clean up potential markdown blocks if the LLM ignored the instruction
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
            
        data = json.loads(response_text.strip())
        findings_data = data.get("findings", [])
        
        findings = []
        for f in findings_data:
            evidence_objs = []
            for e in f.get("evidence", []):
                evidence_objs.append(Evidence(
                    file=e.get("file", ""),
                    start_line=e.get("start_line", 1),
                    end_line=e.get("end_line", 1),
                    symbol=e.get("symbol"),
                    source_excerpt=e.get("source_excerpt", ""),
                    reason=e.get("reason", "")
                ))
            
            findings.append(Finding(
                agent=agent_name,
                finding=f.get("finding", "Unknown Issue"),
                severity=f.get("severity", "low"),
                evidence=evidence_objs,
                impact=f.get("impact", ""),
                recommendation=f.get("recommendation", ""),
                tags=f.get("tags", [])
            ))
            
        logger.info(f"[{agent_name}] LLM returned {len(findings)} findings.")
        return findings
    except Exception as e:
        logger.error(f"[{agent_name}] LLM synthesis failed: {e}")
        return []

def ask_llm_for_json(agent_name: str, system_prompt: str, data_context: str) -> dict:
    """
    Calls the configured LLM provider and expects an arbitrary JSON dictionary back.
    """
    provider = get_chat_provider()
    if not provider:
        logger.warning(f"[{agent_name}] No LLM provider available. Returning empty dict.")
        return {}
        
    full_system_prompt = f"{system_prompt}\n\nYou must return your output as a valid JSON object. Do not wrap it in markdown blocks."
    
    try:
        logger.info(f"[{agent_name}] Calling LLM for JSON analysis...")
        response_text = provider.answer(
            system_prompt=full_system_prompt,
            user_prompt=data_context,
            json_mode=True,
            timeout=120.0
        )
        
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
            
        return json.loads(response_text.strip())
    except Exception as e:
        logger.error(f"[{agent_name}] LLM JSON synthesis failed: {e}")
        return {}
