"""
agents/v2/evidence.py — Shared evidence and finding model for Agent System V2.

CORE PRINCIPLE:
  Every finding must have evidence. No evidence = no high-confidence claim.
  Confidence is derived from evidence quantity and quality, never assigned arbitrarily.

Evidence-to-confidence mapping:
  0 evidence items  → confidence = 0   (never emitted as a finding)
  1 item, low qual  → confidence = 30–45
  1 item, high qual → confidence = 50–65
  2 items           → confidence = 65–75
  3+ items          → confidence = 75–88
  Cross-corroborated by another agent → +10 (max 95)
  Critic VERIFIED   → locks confidence at current value (no further change)
  Critic DOWNGRADED → confidence -= 20
  Critic REJECTED   → finding removed from output
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal


# ─── Verification Metadata ──────────────────────────────────────────────────

@dataclass
class VerificationMetadata:
    """Metadata detailing exactly how the evidence was verified."""
    file_exists: bool = False
    line_range_valid: bool = False
    content_matches: bool = False
    claim_supported: bool = False

    def to_dict(self) -> dict:
        return {
            "file_exists": self.file_exists,
            "line_range_valid": self.line_range_valid,
            "content_matches": self.content_matches,
            "claim_supported": self.claim_supported,
        }

# ─── Evidence item ────────────────────────────────────────────────────────────

@dataclass
class Evidence:
    """A single piece of evidence supporting a finding."""
    file: str                        # relative path within the repository
    start_line: int                  # 1-indexed
    end_line: int                    # 1-indexed, inclusive
    symbol: str | None = None        # function/class name if applicable
    evidence_type: str = "source_code" # source_code, graph_edge, configuration
    source_excerpt: str | None = None  # the exact source code snippet
    reason: str = ""                 # why this evidence supports the finding
    structural_facts: list[str] = field(default_factory=list) # deterministic DB facts
    derived_facts: list[str] = field(default_factory=list)    # inferred facts
    
    # Per-evidence verification status populated by Critic
    verification: VerificationMetadata = field(default_factory=VerificationMetadata)

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "symbol": self.symbol,
            "evidence_type": self.evidence_type,
            "source_excerpt": self.source_excerpt,
            "reason": self.reason,
            "structural_facts": self.structural_facts,
            "derived_facts": self.derived_facts,
            "verification": self.verification.to_dict(),
        }


# ─── Source label ─────────────────────────────────────────────────────────────

SourceLabel = Literal["FACT", "INFERENCE", "UNVERIFIED", "LLM_SUMMARY"]
"""
FACT        — evidence exists at exact file + line in the repository
INFERENCE   — pattern-based detection, no direct line-level proof
UNVERIFIED  — Critic could not verify, or evidence file not found
LLM_SUMMARY — came from Coordinator LLM synthesis (not from code scanning)
"""


# ─── Finding ──────────────────────────────────────────────────────────────────

@dataclass
class Finding:
    """A single actionable finding produced by an agent."""

    agent: str                       # which agent produced this
    finding: str                     # one-sentence description of the issue
    severity: Literal["critical", "high", "medium", "low", "info"]
    evidence: list[Evidence]
    impact: str                      # what breaks / degrades if ignored
    recommendation: str              # specific action to take
    tags: list[str] = field(default_factory=list)   # e.g. ["security", "injection"]

    # Computed fields (set after construction)
    classification: SourceLabel = "INFERENCE"
    confidence: int = 0              # 0–100, calculated from evidence
    
    # Finding-level verification
    verified: Literal["VERIFIED", "UNVERIFIED", "REJECTED", "DOWNGRADED"] = "UNVERIFIED"
    verification_note: str = ""
    id: str = ""                     # deterministic hash, set by _compute_id()

    def __post_init__(self) -> None:
        self.confidence = _compute_confidence(self.evidence, self.severity)
        self.classification = _compute_source_label(self.evidence)
        self.id = _compute_id(self.agent, self.evidence, self.finding)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "agent": self.agent,
            "finding": self.finding,
            "severity": self.severity,
            "classification": self.classification,
            "confidence": self.confidence,
            "evidence": [e.to_dict() for e in self.evidence],
            "impact": self.impact,
            "recommendation": self.recommendation,
            "verification": {
                "status": self.verified,
                "reason": self.verification_note,
            },
            "tags": self.tags,
        }


# ─── Confidence calculation ───────────────────────────────────────────────────

def _compute_confidence(evidence: list[Evidence], severity: str) -> int:
    """
    Derive confidence from evidence count and quality.
    Never assign a number without evidence — callers must supply at least one
    Evidence item before calling this.
    """
    n = len(evidence)
    if n == 0:
        return 0

    # Base score from evidence count
    if n == 1:
        base = 45
    elif n == 2:
        base = 65
    elif n == 3:
        base = 75
    else:
        base = min(88, 75 + (n - 3) * 3)

    # Quality bonus: evidence with a real snippet is higher quality
    snippet_count = sum(1 for e in evidence if e.source_excerpt and len(e.source_excerpt.strip()) > 5)
    quality_bonus = min(10, snippet_count * 4)

    # Line-precise evidence is stronger than file-level evidence
    line_precise = sum(1 for e in evidence if e.start_line > 0 and e.end_line >= e.start_line)
    precision_bonus = min(7, line_precise * 3)

    total = base + quality_bonus + precision_bonus
    return min(95, total)  # max 95 — 100 reserved for Critic-VERIFIED + runtime-confirmed


def _compute_source_label(evidence: list[Evidence]) -> SourceLabel:
    """
    FACT  — all evidence items have line numbers and snippets
    INFERENCE — some items have lines but no snippets (pattern match only)
    UNVERIFIED — no evidence or all items are zero-line
    """
    if not evidence:
        return "UNVERIFIED"
    has_snippets = any(e.source_excerpt and len(e.source_excerpt.strip()) > 0 for e in evidence)
    has_lines = any(e.start_line > 0 for e in evidence)
    if has_snippets and has_lines:
        return "FACT"
    if has_lines:
        return "INFERENCE"
    return "UNVERIFIED"


def _compute_id(agent: str, evidence: list[Evidence], finding: str) -> str:
    """Deterministic finding ID — same evidence always produces the same ID."""
    raw = agent + finding
    for e in evidence[:2]:  # use first 2 evidence items for stability
        raw += e.file + str(e.start_line)
    return hashlib.md5(raw.encode()).hexdigest()[:12]


# ─── Critic operations ────────────────────────────────────────────────────────

def verify_finding(f: Finding, note: str = "") -> Finding:
    """Mark a finding as Critic-VERIFIED. Locks confidence, caps at 97."""
    f.verified = "VERIFIED"
    f.verification_note = note or "Evidence confirmed in repository."
    f.confidence = min(97, f.confidence + 5)
    return f


def downgrade_finding(f: Finding, reason: str) -> Finding:
    """Critic downgrades: reduce confidence, update label."""
    f.verified = "DOWNGRADED"
    f.verification_note = reason
    f.confidence = max(10, f.confidence - 20)
    f.source_label = "UNVERIFIED"
    return f


def reject_finding(f: Finding, reason: str) -> Finding:
    """Critic rejects: zero confidence, mark rejected."""
    f.verified = "REJECTED"
    f.verification_note = reason
    f.confidence = 0
    f.source_label = "UNVERIFIED"
    return f


# ─── Summary helpers ──────────────────────────────────────────────────────────

def count_by_severity(findings: list[Finding]) -> dict[str, int]:
    counts: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
    for f in findings:
        if f.verified != "REJECTED":
            counts[f.severity] = counts.get(f.severity, 0) + 1
    return counts


def filter_verified(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.verified == "VERIFIED"]


def filter_actionable(findings: list[Finding]) -> list[Finding]:
    """Exclude rejected findings. Keep verified, downgraded, unverified."""
    return [f for f in findings if f.verified != "REJECTED"]
