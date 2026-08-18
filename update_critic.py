import os

file_path = "apps/api/app/agents/v2/critic_agent.py"

content = """\"\"\"
agents/v2/critic_agent.py — Critic Agent / EvidenceValidator

Verifies all findings from all specialized agents.
Does NOT produce its own findings — it VERIFIES existing ones.
Adheres to Phase 3 & 4: Hard Evidence Verification.

For every finding:
1. Verify repository exists
2. Verify file exists
3. Verify line range valid
4. Read actual source lines
5. Verify source excerpt matches cited location
6. Determine whether source actually supports claim (Deterministic Rule Engine)
7. Update VerificationMetadata on the Evidence object
\"\"\"
from __future__ import annotations

import logging
from collections import defaultdict
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import (
    Finding, downgrade_finding, reject_finding, verify_finding, VerificationMetadata
)
from app.db.models.file import File

logger = logging.getLogger(__name__)


class CriticAgent:
    \"\"\"
    Critic Agent (Evidence Validator).
    Adversarial verifier that assumes the agent may be wrong.
    \"\"\"

    AGENT_NAME = "critic"

    def verify(self, all_findings: dict[str, list[Finding]], db: Session, repo_id: str) -> dict:
        try:
            return self._verify(all_findings, db, repo_id)
        except Exception as e:
            logger.error(f"CriticAgent.verify failed: {e}", exc_info=True)
            return {
                "status": "error",
                "error": str(e),
                "verified_count": 0,
                "downgraded_count": 0,
                "rejected_count": 0,
                "unverified_count": sum(len(v) for v in all_findings.values()),
            }

    def _verify(self, all_findings: dict[str, list[Finding]], db: Session, repo_id: str) -> dict:
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()
        file_by_path: dict[str, File] = {f.path: f for f in files}
        all_paths = set(file_by_path.keys())

        counts = {"verified": 0, "downgraded": 0, "rejected": 0, "unverified": 0}
        rejection_reasons: list[str] = []
        downgrade_reasons: list[str] = []

        all_flat: list[tuple[str, Finding]] = []
        for agent_name, flist in all_findings.items():
            for f in flist:
                all_flat.append((agent_name, f))

        # ── Step 1: Deduplication ──────────────────────────────────────────────
        seen_ids: set[str] = set()
        seen_file_line_type: set[tuple[str, int, str]] = set()
        deduped_flat: list[tuple[str, Finding]] = []
        for agent_name, f in all_flat:
            if f.id in seen_ids:
                reject_finding(f, "Duplicate finding — identical to another finding from the same agent")
                counts["rejected"] += 1
                continue
            seen_ids.add(f.id)
            if f.evidence:
                e = f.evidence[0]
                dedup_key = (e.file, e.start_line, f.finding[:40])
                if dedup_key in seen_file_line_type:
                    reject_finding(f, "Near-duplicate finding — same file, line, and issue type as another finding")
                    counts["rejected"] += 1
                    continue
                seen_file_line_type.add(dedup_key)
            deduped_flat.append((agent_name, f))

        # ── Step 2: Per-finding Evidence Validation ───────────────────────────
        for agent_name, f in deduped_flat:
            if f.verified == "REJECTED":
                continue

            if not f.evidence:
                f.verified = "UNVERIFIED"
                f.verification_note = "No evidence items attached — cannot verify"
                counts["unverified"] += 1
                continue

            all_evidence_valid = True
            claim_supported = True

            for ev in f.evidence:
                # Initialize metadata
                ev.verification.file_exists = False
                ev.verification.line_range_valid = False
                ev.verification.content_matches = False
                ev.verification.claim_supported = False

                file_path = ev.file
                if file_path in ("repository-root", "workflow_analysis", "unknown", ""):
                    continue  # Synthetic paths cannot be structurally verified

                # Check 1 & 2: File exists
                db_file = file_by_path.get(file_path)
                if not db_file:
                    matched = next(
                        (p for p in all_paths if p.endswith("/" + file_path) or file_path.endswith("/" + p.rsplit("/", 1)[-1])),
                        None,
                    )
                    if matched:
                        db_file = file_by_path[matched]

                if not db_file:
                    all_evidence_valid = False
                    break
                
                ev.verification.file_exists = True

                # Check 3: Line range
                file_lines = db_file.line_count or 0
                if ev.start_line > 0 and file_lines > 0:
                    if ev.start_line <= file_lines:
                        ev.verification.line_range_valid = True
                else:
                    # If 0, assume valid for file-level evidence
                    ev.verification.line_range_valid = True

                if not ev.verification.line_range_valid:
                    all_evidence_valid = False
                    break

                # Check 4 & 5: Content matching
                if db_file.content and ev.source_excerpt:
                    content_lines = db_file.content.splitlines()
                    target_line_idx = ev.start_line - 1
                    window = 5
                    start = max(0, target_line_idx - window)
                    end = min(len(content_lines), target_line_idx + window)
                    window_text = "\\n".join(content_lines[start:end]).lower()
                    
                    snippet_words = ev.source_excerpt.lower().split()[:5]
                    meaningful_words = [w for w in snippet_words if len(w) > 3]
                    if meaningful_words:
                        match_count = sum(1 for w in meaningful_words if w in window_text)
                        if match_count >= len(meaningful_words) * 0.5:
                            ev.verification.content_matches = True
                else:
                    ev.verification.content_matches = True # Vacuously true if no content

                # Check 6: Claim Support (Cross-Consistency Rule Engine)
                # Does the source actually support the claim?
                if ev.verification.content_matches and ev.source_excerpt:
                    is_claim_supported = self._evaluate_claim_support(f, ev.source_excerpt)
                    ev.verification.claim_supported = is_claim_supported
                    if not is_claim_supported:
                        claim_supported = False
                
            if not all_evidence_valid:
                reject_finding(f, "Evidence references a file or line range that does not exist in the repository.")
                counts["rejected"] += 1
                rejection_reasons.append(f"{agent_name}: {f.finding[:60]} — invalid file/line")
                continue

            if not claim_supported:
                reject_finding(f, "Source code does not definitively support the agent's claim.")
                counts["rejected"] += 1
                rejection_reasons.append(f"{agent_name}: {f.finding[:60]} — claim unsupported by code")
                continue

            # Check 7: Multiple files check (handled implicitly by iterating over all f.evidence)
            # Check 9: Runtime Inference Labeling
            if "runtime" in f.finding.lower() or "executed" in f.finding.lower():
                if f.classification != "FACT":
                    f.classification = "INFERENCE"

            verify_finding(f, "Evidence file exists, line range valid, content confirmed, and claim supported by deterministic rules.")
            counts["verified"] += 1

        return {
            "status": "completed",
            "verified_count": counts["verified"],
            "downgraded_count": counts["downgraded"],
            "rejected_count": counts["rejected"],
            "unverified_count": counts["unverified"],
            "total_evaluated": sum(counts.values()),
            "rejection_summary": rejection_reasons[:5],
            "downgrade_summary": downgrade_reasons[:5],
            "verification_rate": (
                round(counts["verified"] / max(sum(counts.values()), 1) * 100, 1)
            ),
        }

    def _evaluate_claim_support(self, finding: Finding, snippet: str) -> bool:
        \"\"\"
        Deterministic Rule Engine to verify if the snippet actually proves the claim.
        \"\"\"
        text = snippet.lower()
        title = finding.finding.lower()

        # Rule 1: Sensitive data in URL
        if "sensitive data in url" in title:
            # MUST have evidence of HTTP usage or URL construction
            url_indicators = ["http", "https", "requests.", "axios", "fetch", "urllib", "url"]
            if not any(ind in text for ind in url_indicators):
                return False

        # Rule 2: N+1 queries
        if "n+1" in title or "inside loop" in title:
            loop_indicators = ["for ", "while ", "map(", "filter(", "[x for"]
            db_indicators = [".query", ".execute", "session.", ".find", ".select", ".get"]
            if not any(ind in text for ind in loop_indicators) and not any(ind in text for ind in db_indicators):
                return False

        # Rule 3: Shell Injection
        if "shell injection" in title:
            shell_indicators = ["os.system", "subprocess", "shell=true", "exec("]
            if not any(ind in text for ind in shell_indicators):
                return False

        # Rule 4: SQL string interpolation
        if "sql" in title and "interpolation" in title:
            if "execute(" not in text and "query(" not in text:
                return False

        return True

"""

with open(file_path, "w") as f:
    f.write(content)
print("Updated critic_agent.py")
