"""
Deterministic Claim Validator for RepoBrain.

Validates LLM claims against EvidencePack with provenance preservation.
No LLM calls - purely deterministic validation based on evidence.
"""
from __future__ import annotations

import logging
import re
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass

from app.services.evidence_gate import Evidence
from app.schemas.repository_brain import EvidenceRef, EvidenceStatus, EvidenceSourceType
from app.services.evidence_pack_service import EvidencePackContext

logger = logging.getLogger(__name__)


@dataclass
class ValidatedClaim:
    """A claim with validation result."""
    text: str
    original_state: str  # FACT, INFERENCE, etc.
    validated: bool
    classification: str  # DIRECT_FACT, STRONG_INFERENCE, WEAK_INFERENCE, UNSUPPORTED
    provenance: EvidenceStatus  # VERIFIED, INFERRED, WEAK, UNKNOWN
    confidence: float
    supporting_evidence: List[EvidenceRef]
    evidence_citations: List[str]  # citation IDs from EvidencePack
    reason: str
    requires_relationship: bool = False
    relationship_verified: bool = False


@dataclass
class ValidationResult:
    """Result of claim validation."""
    validated_claims: List[ValidatedClaim]
    overall_confidence: float
    verified_count: int
    unsupported_count: int
    partial_count: int
    provenance_distribution: Dict[str, int]


class DeterministicClaimValidator:
    """
    Deterministic claim validator using EvidencePack.
    
    Validates claims by:
    1. Resolving citations to actual evidence
    2. Checking if evidence supports the claim
    3. Preserving provenance (no escalation)
    4. Verifying relationships when claimed
    """
    
# Patterns for detecting relationship claims
    RELATIONSHIP_PATTERNS = [
        # Code relationship verbs with code-like subjects/objects
        # Subject must have at least one uppercase letter (code-like)
        # Use inline flags: (?i) for verb part only
        r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+(?i:calls?|invokes?)\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)',
        r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+(?i:depends?)\s+on\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)',
        r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+(?i:uses?)\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)',
        r'(?:^|\s)(?:goes?\s+to)\s+([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)',
        r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*→\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)',
    ]
    
    # Patterns for specific technical claims
    TECH_CLAIM_PATTERNS = {
        "framework": r"\b(spring|fastapi|django|express|nestjs|koa|flask|rails|laravel)\b",
        "database": r"\b(postgresql|mysql|sqlite|mongodb|redis|oracle|sqlserver)\b",
        "orm": r"\b(sqlalchemy|prisma|typeorm|sequelize|mongoose|hibernate|jpa|django orm)\b",
        "language": r"\b(python|java|javascript|typescript|go|rust|c\#|ruby|php)\b",
        "endpoint": r"\b(GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9/{}]+",
        "table": r"\b(users?|orders?|products?|accounts?|transactions?)\b",
    }
    
    def __init__(self):
        self.citation_to_evidence: Dict[str, Evidence] = {}
        self.citation_to_ref: Dict[str, EvidenceRef] = {}
        self.file_to_evidence: Dict[str, Evidence] = {}
        self.file_to_ref: Dict[str, EvidenceRef] = {}
    
    def validate(
        self,
        answer: str,
        claims: List[Dict[str, Any]],
        evidence_pack: EvidencePackContext,
        gated_evidence: List[Evidence],
        *,
        file_line_counts: Optional[Dict[str, int]] = None,
        expected_repo_id: Optional[str] = None,
        expected_commit_sha: Optional[str] = None,
    ) -> ValidationResult:
        """
        Validate all claims against evidence pack.
        
        Args:
            answer: The full LLM answer
            claims: List of claims from LLM (with text, state, evidence)
            evidence_pack: EvidencePackContext with citation map and formatted evidence
            gated_evidence: Original gated evidence list for additional context
            file_line_counts: Optional map of repo-relative path -> total line count
            expected_repo_id: Optional repository ID for cross-repo citation rejection
            expected_commit_sha: Optional commit SHA for stale citation rejection
            
        Returns:
            ValidationResult with validated claims and statistics
        """
        self._file_line_counts = file_line_counts or {}
        self._expected_repo_id = expected_repo_id
        self._expected_commit_sha = expected_commit_sha

        # Build citation lookup from evidence pack
        self._build_citation_lookup(evidence_pack, gated_evidence)
        
        validated_claims = []
        provenance_counts = {"VERIFIED": 0, "INFERRED": 0, "WEAK": 0, "UNKNOWN": 0}
        
        for claim in claims:
            validated = self._validate_single_claim(claim, evidence_pack)
            validated_claims.append(validated)
            provenance_counts[validated.provenance.value] += 1
        
        # Compute overall confidence
        overall_confidence = self._compute_overall_confidence(validated_claims, evidence_pack)
        
        # Count results
        verified_count = sum(1 for c in validated_claims if c.validated)
        unsupported_count = sum(1 for c in validated_claims if not c.validated)
        partial_count = sum(1 for c in validated_claims if c.requires_relationship and not c.relationship_verified)
        
        return ValidationResult(
            validated_claims=validated_claims,
            overall_confidence=overall_confidence,
            verified_count=verified_count,
            unsupported_count=unsupported_count,
            partial_count=partial_count,
            provenance_distribution=provenance_counts
        )
    
    def _build_citation_lookup(
        self,
        evidence_pack: EvidencePackContext,
        gated_evidence: List[Evidence]
    ):
        """Build lookup from citation ID to evidence and from file to evidence/ref."""
        self.citation_to_evidence = {}
        self.citation_to_ref = {}
        self.file_to_evidence = {}
        self.file_to_ref = {}
        
        # From evidence pack citation map
        for evidence_id, citation in evidence_pack.citation_map.items():
            # Find the evidence in gated_evidence
            for e in gated_evidence:
                if e.evidence_id == evidence_id:
                    self.citation_to_evidence[citation] = e
                    break
            
            # Find the evidence ref
            for ref in evidence_pack.pack.evidence_refs:
                if ref.evidence_id == evidence_id:
                    self.citation_to_ref[citation] = ref
                    break
        
        # Build file_to_evidence_list for fallback - include ALL evidence for each file
        self.file_to_evidence_list = {}
        for e in gated_evidence:
            if e.file and e.file != "unknown":
                if e.file not in self.file_to_evidence_list:
                    self.file_to_evidence_list[e.file] = []
                self.file_to_evidence_list[e.file].append(e)
        
        # Also index by file for fallback - prioritize higher provenance for single lookup
        provenance_order = {
            EvidenceStatus.VERIFIED: 4,
            EvidenceStatus.INFERRED: 3,
            EvidenceStatus.WEAK: 2,
            EvidenceStatus.UNKNOWN: 1
        }
        for e in gated_evidence:
            if e.file and e.file != "unknown":
                status_str = e.provenance_status or "UNKNOWN"
                try:
                    status = EvidenceStatus(status_str)
                except ValueError:
                    status = EvidenceStatus.UNKNOWN
                order = provenance_order.get(status, 0)
                
                if e.file not in self.file_to_evidence:
                    self.file_to_evidence[e.file] = e
                else:
                    # Keep higher provenance evidence
                    existing = self.file_to_evidence[e.file]
                    existing_status_str = existing.provenance_status or "UNKNOWN"
                    try:
                        existing_status = EvidenceStatus(existing_status_str)
                    except ValueError:
                        existing_status = EvidenceStatus.UNKNOWN
                    existing_order = provenance_order.get(existing_status, 0)
                    
                    if order > existing_order:
                        self.file_to_evidence[e.file] = e
        
        # Index evidence refs by file
        for ref in evidence_pack.pack.evidence_refs:
            if ref.file and ref.file != "unknown":
                self.file_to_ref[ref.file] = ref
    
    def _validate_single_claim(
        self,
        claim: Dict[str, Any],
        evidence_pack: EvidencePackContext
    ) -> ValidatedClaim:
        """Validate a single claim."""
        text = claim.get("text", "")
        original_state = claim.get("state", "INFERENCE")
        cited_evidence = claim.get("evidence", [])
        
        # Resolve cited evidence
        supporting_refs = []
        supporting_evidence = []
        evidence_citations = []
        
        # Never allow generated summary pseudo-files to independently verify claims (no circular verification).
        def _is_generated_summary_file(fp: str | None) -> bool:
            s = (fp or "").strip()
            return s.startswith("[") and s.endswith("]")

        def _is_doc_or_data_file(fp: str | None) -> bool:
            pl = (fp or "").replace("\\", "/").lower()
            return pl.endswith((".md", ".rst", ".txt", ".log")) or "/research_runs/" in pl or "/data/" in pl and pl.endswith(".json")

        def _infer_claim_type(claim_text: str) -> str:
            t = (claim_text or "").lower()
            if re.search(r"\b(get|post|put|patch|delete|head|options)\s+/[a-z0-9_{}\[\]:/-]*", t):
                return "endpoint"
            if re.search(r"\b(database|sqlite|postgres|postgresql|mysql|mongodb|dynamodb|supabase|elasticsearch|redis)\b", t):
                return "database"
            if re.search(r"\b(calls?|invokes?|triggers?|executes?|transitions?|edges?|routes?\s+to|proxies?\s+to|workflow)\b", t):
                return "execution"
            if re.search(r"\b(password|md5|sha1|hardcoded|api\s*key|secret|sql\s+injection|vulnerability|xss)\b", t):
                return "security"
            if re.search(r"\b(n\+1|query\s+in\s+(?:a\s+)?loop|blocking\s+i/o|time\.sleep|unbounded\s+query)\b", t):
                return "performance"
            if re.search(r"\b(framework|library|orm|uses|built\s+with|implemented\s+in|frontend|backend|orchestration)\b", t):
                return "technology"
            return "general"

        def _check_typed_evidence(claim_type: str, claim_text: str, ev_list: List[Evidence]) -> tuple[bool, str]:
            """Verify semantic support appropriate to claim type (strictly stronger than 2-token overlap)."""
            if not ev_list:
                return False, "No supporting evidence attached"
            tl = claim_text.lower()
            # Filter out generated data/logs/markdown for executable/technical claims
            exec_evs = [e for e in ev_list if not _is_doc_or_data_file(getattr(e, "file", ""))]
            corpus = "\n".join(getattr(e, "content", "") or "" for e in (exec_evs or ev_list))
            cl = corpus.lower()

            if claim_type == "endpoint":
                if not exec_evs:
                    return False, "Endpoint claim requires executable route source, not docs/logs/data"
                m = re.search(r"\b(get|post|put|patch|delete|head|options)\s+(/[a-z0-9_{}\[\]:/-]*)", tl)
                if not m:
                    return False, "Endpoint claim missing HTTP method and route path"
                method, rpath = m.group(1), m.group(2)
                norm_rpath = re.sub(r"(\{[^}]+\}|\[[^\]]+\]|:[a-zA-Z_]\w*)", "{p}", rpath)
                # Reject unittest.mock.patch falsely presented as HTTP PATCH
                if method == "patch" and "mock" in cl and "patch(" in cl and "@router.patch" not in cl and "@app.patch" not in cl:
                    return False, "Evidence is unittest.mock.patch, not an HTTP PATCH route"
                method_hit = bool(re.search(rf"(@\w+\.{method}\s*\(|export\s+(?:async\s+)?function\s+{method.upper()}|method['\"]?\s*[:=]\s*['\"]{method})", corpus, re.I))
                path_parts = [seg for seg in norm_rpath.split("/") if seg and seg != "{p}"]
                if not path_parts:
                    path_hit = rpath == "/" and bool(re.search(rf"\.{method}\s*\(\s*['\"]\/['\"]", corpus, re.I))
                else:
                    # Require ALL static path segments (catches wrong router prefixes like /v2/sessions vs /api/v1/sessions!)
                    path_hit = (rpath.lower() in cl) or all(re.search(rf"(?:/|['\"]){re.escape(seg)}(?:/|['\"]|\?|$)", cl) for seg in path_parts)
                if method_hit and path_hit:
                    return True, f"Verified {method.upper()} route declaration and path in source"
                return False, f"Source evidence does not confirm HTTP {method.upper()} {rpath}"

            if claim_type == "database":
                if not exec_evs:
                    return False, "Database claim requires executable driver/config/import evidence, not docs/logs"
                # Strip Python/JS comment lines before checking driver imports so `# import psycopg2` never verifies!
                non_comment_lines = [
                    ln for ln in corpus.splitlines()
                    if not ln.lstrip().startswith(("#", "//", "/*", "*"))
                ]
                active_corpus = "\n".join(non_comment_lines)
                active_cl = active_corpus.lower()
                active_pat = re.compile(
                    r"(?:^|\n)\s*(?:from|import)\s+(?:sqlite3|aiosqlite|psycopg|psycopg2|asyncpg|pymysql|aiomysql|pymongo|motor|redis|aioredis|ioredis)|"
                    r"\b(?:create_async_engine|create_engine|sqlite_insert|mongoose\.connect|new\s+PrismaClient|MongoClient|AsyncIOMotorClient|redis\.Redis|Redis\.from_url)\b|"
                    r"sqlalchemy\.dialects",
                    re.I,
                )
                default_only = bool(re.search(r"(?:redis|postgres|postgresql|mysql|mongodb)(?:\+\w+)?://", active_cl)) and not active_pat.search(active_corpus)
                if default_only and not any(k in tl for k in ("default", "config", "not active", "unused", "unconfirmed")):
                    return False, "Evidence shows only a configuration URL default string, not active database/cache usage"
                if active_pat.search(active_corpus):
                    # Guard against claiming an unused/negated database is active
                    if re.search(r"\b(?:does not use|not used|disabled|unused|removed)\b", active_cl) and not any(k in tl for k in ("not ", "unused", "disabled", "does not")):
                        return False, "Source evidence contradicts active database usage claim"
                    return True, "Active driver/engine/import evidence confirmed"
                if default_only and any(k in tl for k in ("default", "not active", "no driver", "unused", "unconfirmed")):
                    return True, "Configuration default confirmed accurately as unconfirmed/non-active"
                return False, "No active driver import, engine initialization, or database usage in non-comment source"

            if claim_type == "execution":
                if not exec_evs:
                    return False, "Execution/workflow claim requires executable source evidence"
                if re.search(r"(?:\badd_edge\s*\(|\badd_conditional_edges\s*\(|\binclude_router\s*\(|\bStateGraph\s*\(|\bawait\s+\w+\.|\w+\([^)]*\))", corpus):
                    return True, "Resolved call/edge/workflow registration found in source"
                return False, "Evidence shows only imports/definitions without resolved call or workflow transition"

            if claim_type == "security":
                if not exec_evs:
                    return False, "Security claim requires executable source evidence"
                if re.search(r"(?:hashlib\.(?:md5|sha1)|api_key|password|secret|os\.system|shell\s*=\s*true|execute\s*\(\s*f['\"])", cl):
                    return True, "Rule-relevant security construct present in source excerpt"
                return False, "Cited excerpt lacks the rule-relevant security construct"

            if claim_type == "performance":
                if not exec_evs:
                    return False, "Performance claim requires executable source evidence"
                if re.search(r"(?:\b(?:for|while)\b.*(?:\.execute|\.query|\.filter|\.find_one)|time\.sleep|requests\.(?:get|post)|\.all\s*\()", corpus, re.S | re.I):
                    return True, "Rule-relevant performance construct present in source excerpt"
                return False, "Cited excerpt lacks the rule-relevant performance construct"

            if claim_type == "technology":
                if not exec_evs:
                    return False, "Technology claim requires source import or manifest evidence, not docs/logs"
                if re.search(r"(?:^\s*(?:from|import)\s+|require\s*\(|\"dependencies\"|\"devDependencies\"|install_requires|\[project\])", corpus, re.M):
                    return True, "Import or manifest declaration present in evidence"
                return False, "Evidence lacks import or manifest declaration for technology claim"

            return True, "General claim checked against cited evidence"

        # Filter cited evidence against generated summaries, wrong repo/commit, & invalid line bounds
        file_line_counts = getattr(self, "_file_line_counts", None) or {}
        expected_repo_id = getattr(self, "_expected_repo_id", None)
        expected_commit_sha = getattr(self, "_expected_commit_sha", None)

        def _is_valid_line_range(ef: str, ls: Any, le: Any) -> bool:
            if ls is None:
                return True
            try:
                ls_i = int(ls)
                le_i = int(le) if le is not None else ls_i
            except (TypeError, ValueError):
                return False
            if ls_i < 1 or le_i < ls_i:
                return False
            max_lines = file_line_counts.get(ef)
            if max_lines is not None and (ls_i > max_lines or le_i > max_lines):
                return False
            return True

        cleaned_cited = []
        for ev in (cited_evidence or []):
            if isinstance(ev, dict):
                ef = str(ev.get("file", "") or "")
                ls = ev.get("line") or ev.get("start_line")
                le = ev.get("line_end") or ev.get("end_line")
                ev_repo = ev.get("repository_id") or ev.get("repo_id")
                ev_sha = ev.get("commit_sha")
                if _is_generated_summary_file(ef):
                    continue
                if expected_repo_id and ev_repo and str(ev_repo) != str(expected_repo_id):
                    continue
                if expected_commit_sha and ev_sha and str(ev_sha) != str(expected_commit_sha):
                    continue
                if not _is_valid_line_range(ef, ls, le):
                    continue
                cleaned_cited.append(ev)
            else:
                ef = str(ev)
                if not _is_generated_summary_file(ef):
                    cleaned_cited.append({"file": ef})
        cited_evidence = cleaned_cited

        # Strict fallback lookup: exact file/path mention only (NO blind 2-token overlap verification!)
        if not cited_evidence and text:
            tl = text.lower()
            for ref in evidence_pack.pack.evidence_refs:
                if not ref.file or ref.file == "unknown" or _is_generated_summary_file(ref.file):
                    continue
                fname = ref.file.split("/")[-1].lower()
                if ref.file.lower() in tl or (len(fname) >= 5 and fname in tl):
                    cited_evidence.append({"file": ref.file})

        # Deduplicate cited files while preserving order
        dedup_cited = []
        seen_ev_files: set[str] = set()
        for ev_citation in cited_evidence:
            ev_file = (ev_citation.get("file", "") if isinstance(ev_citation, dict) else str(ev_citation)).strip()
            if not ev_file or ev_file in seen_ev_files or _is_generated_summary_file(ev_file):
                continue
            seen_ev_files.add(ev_file)
            dedup_cited.append(ev_citation)
        cited_evidence = dedup_cited[:4]

        for ev_citation in cited_evidence:
            ev_file = ev_citation.get("file", "") if isinstance(ev_citation, dict) else str(ev_citation)
            
            # Find all evidence for this file (there may be multiple with different provenance)
            matched_evidence_list = []
            matched_ref = None
            
            # Try to find by exact file match in evidence_refs
            if ev_file in self.file_to_ref:
                matched_ref = self.file_to_ref[ev_file]
                # Validate line bounds (including actual file length when provided)
                if not _is_valid_line_range(matched_ref.file, matched_ref.line, matched_ref.line_end):
                    matched_ref = None
                else:
                    matched_evidence_list = self.file_to_evidence_list.get(ev_file, [])
                    primary_evidence = self.file_to_evidence.get(ev_file)
                    if primary_evidence and primary_evidence not in matched_evidence_list:
                        matched_evidence_list.insert(0, primary_evidence)
                    if matched_ref.evidence_id in evidence_pack.citation_map:
                        evidence_citations.append(evidence_pack.citation_map[matched_ref.evidence_id])
            
            # Try partial file match (e.g., "User.java" matches "src/main/java/User.java")
            if not matched_ref:
                for ref_file, ref in self.file_to_ref.items():
                    if ev_file and (ref_file.endswith(ev_file) or ev_file.endswith(ref_file)):
                        if not _is_valid_line_range(ref.file, ref.line, ref.line_end):
                            continue
                        matched_ref = ref
                        matched_evidence_list = self.file_to_evidence_list.get(ref_file, [])
                        primary_evidence = self.file_to_evidence.get(ref_file)
                        if primary_evidence and primary_evidence not in matched_evidence_list:
                            matched_evidence_list.insert(0, primary_evidence)
                        if ref.evidence_id in evidence_pack.citation_map:
                            evidence_citations.append(evidence_pack.citation_map[ref.evidence_id])
                        break
            
            if matched_ref:
                supporting_refs.append(matched_ref)
            supporting_evidence.extend(matched_evidence_list)
        
        # Determine if claim requires relationship verification
        requires_relationship = self._requires_relationship(text)
        relationship_verified = False
        claim_type = _infer_claim_type(text)
        typed_ok, typed_reason = _check_typed_evidence(claim_type, text, supporting_evidence)

        # Check if evidence supports the claim
        classification, provenance, confidence, reason, relationship_verified = self._classify_claim(
            text, original_state, supporting_evidence, supporting_refs, requires_relationship
        )

        # Enforce claim-type-aware semantic verification gate (prevents keyword-only false VERIFIED!)
        if claim_type != "general" and not typed_ok:
            classification = "WEAK_INFERENCE" if supporting_refs else "UNSUPPORTED"
            provenance = EvidenceStatus.INFERRED if supporting_refs else EvidenceStatus.UNKNOWN
            confidence = min(confidence, 0.35 if supporting_refs else 0.0)
            reason = f"[{claim_type}] {typed_reason}"
        elif claim_type == "general" and classification == "DIRECT_FACT" and not supporting_refs:
            classification = "UNSUPPORTED"
            provenance = EvidenceStatus.UNKNOWN
            confidence = 0.0
        
        # A claim is validated if:
        # 1. Classification is not UNSUPPORTED
        # 2. If relationship is required, it must be verified OR it's a partial chain (STRONG_INFERENCE with INFERRED provenance)
        is_partial_chain = (classification == "STRONG_INFERENCE" and 
                            provenance == EvidenceStatus.INFERRED and 
                            requires_relationship and 
                            not relationship_verified)
        validated = classification != "UNSUPPORTED" and (not requires_relationship or relationship_verified or is_partial_chain)
        
        return ValidatedClaim(
            text=text,
            original_state=original_state,
            validated=validated,
            classification=classification,
            provenance=provenance,
            confidence=confidence,
            supporting_evidence=supporting_refs,
            evidence_citations=evidence_citations,
            reason=reason,
            requires_relationship=requires_relationship,
            relationship_verified=relationship_verified
        )
    
    def _requires_relationship(self, text: str) -> bool:
        """Check if claim makes a relationship assertion."""

        # Words that should not be treated as code entities (common in claims)
        claim_words = {"which", "that", "who", "this", "the", "it", "he", "she", "they", 
                       "we", "you", "i", "a", "an", "the", "and", "or", "but", "if",
                       "then", "else", "when", "where", "how", "why", "what",
                       "application", "project", "system", "code", "module", 
                       "component", "service", "library",
                       "framework", "platform", "environment", "configuration",
                       "database", "server", "client", "api", "interface",
                       "implementation", "function", "method",
                       "verified", "inferred", "weak", "unknown", "fact", "inference",
                       "strong", "direct", "partial", "chain", "because", "since",
                       "therefore", "thus", "hence", "given", "based", "on",
                       "postgresql", "mysql", "sqlite", "mongodb", "redis", "oracle", "sqlserver",
                       "spring", "jpa", "hibernate", "sqlalchemy", "prisma", "typeorm", "sequelize",
                       "mongoose", "django", "fastapi", "express", "flask", "rails", "laravel"}

        # Check for relationship verbs with code-like context
        for pattern in [
            r"\b(calls?|invokes?)\b",
            r"\bdepends?\s+on\b",
            r"\buses?\b",
            r"\bgoes?\s+to\b",
            r"→",
        ]:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                before = text[:match.start()].strip()
                words_before = before.split()
                # Check up to 3 words immediately preceding the verb
                for source in reversed(words_before[-3:]):
                    if source.lower() in claim_words:
                        continue
                    if (any(c.isupper() for c in source) or "." in source) and source.lower() not in claim_words:
                        return True
        return False

    def _classify_claim(
        self,
        text: str,
        original_state: str,
        supporting_evidence: List[Evidence],
        supporting_refs: List[EvidenceRef],
        requires_relationship: bool
    ) -> Tuple[str, EvidenceStatus, float, str, bool]:
        """
        Classify claim based on evidence support.
        
        Returns: (classification, provenance, confidence, reason, relationship_verified)
        """
        if not supporting_evidence:
            return "UNSUPPORTED", EvidenceStatus.UNKNOWN, 0.0, "No supporting evidence found", False
        
        # Check if claim content is supported by evidence content
        content_supported, content_reason = self._check_content_support(text, supporting_evidence)
        
        if not content_supported:
            return "UNSUPPORTED", EvidenceStatus.UNKNOWN, 0.1, content_reason, False
        
        relationship_verified = False
        # Determine relationship provenance if relationship is required
        relationship_provenance = None
        if requires_relationship:
            relationship_verified, rel_reason = self._verify_relationship(text, supporting_evidence, [])
            if not relationship_verified:
                # For partial chains where all primary entities are VERIFIED,
                # allow validation with INFERRED provenance for the relationship
                primary_entities = self._extract_primary_entities(text)
                all_entities_verified = True
                for entity in primary_entities:
                    entity_found = False
                    for e in supporting_evidence:
                        if self._term_in_evidence_static(entity, e):
                            if e.provenance_status != "VERIFIED":
                                all_entities_verified = False
                            entity_found = True
                            break
                    if not entity_found:
                        all_entities_verified = False
                        break
                
                if all_entities_verified and primary_entities:
                    # Partial chain: all entities verified, relationship inferred
                    return "STRONG_INFERENCE", EvidenceStatus.INFERRED, 0.7, f"Partial chain: entities verified, relationship inferred", False
                
                return "WEAK_INFERENCE", EvidenceStatus.UNKNOWN, 0.3, f"Content supported but relationship not verified", False
            
            # Get the provenance of the relationship evidence
            relationship_provenance = self._get_relationship_provenance(text, supporting_evidence)
        
        # Use relationship provenance if relationship is required, otherwise max provenance
        if requires_relationship and relationship_provenance:
            provenance = relationship_provenance
        else:
            provenance = self._determine_provenance(supporting_evidence)
        
        # Determine classification based on provenance and original state
        if provenance == EvidenceStatus.VERIFIED:
            if original_state == "FACT":
                return "DIRECT_FACT", EvidenceStatus.VERIFIED, 0.95, "Verified by direct AST/framework evidence", relationship_verified
            elif requires_relationship and relationship_verified:
                return "STRONG_INFERENCE", EvidenceStatus.VERIFIED, 0.9, "Verified by direct evidence with verified relationship", True
            else:
                return "DIRECT_FACT", EvidenceStatus.VERIFIED, 0.9, "Verified by direct evidence", relationship_verified
        
        elif provenance == EvidenceStatus.INFERRED:
            if original_state == "FACT":
                return "STRONG_INFERENCE", EvidenceStatus.INFERRED, 0.75, "Supported by inferred graph relationships", relationship_verified
            elif requires_relationship and relationship_verified:
                return "STRONG_INFERENCE", EvidenceStatus.INFERRED, 0.7, "Inferred with verified relationship", True
            else:
                return "WEAK_INFERENCE", EvidenceStatus.INFERRED, 0.6, "Supported by inferred relationships", relationship_verified
        
        elif provenance == EvidenceStatus.WEAK:
            if original_state == "FACT":
                return "WEAK_INFERENCE", EvidenceStatus.WEAK, 0.5, "Supported by lexical/metadata evidence only", relationship_verified
            else:
                return "WEAK_INFERENCE", EvidenceStatus.WEAK, 0.4, "Weak evidence support", relationship_verified
        
        else:  # UNKNOWN
            return "UNSUPPORTED", EvidenceStatus.UNKNOWN, 0.1, "No reliable evidence", False
    
    def _get_relationship_provenance(self, text: str, evidence_list: List[Evidence]) -> Optional[EvidenceStatus]:
        """Get the provenance of the relationship evidence for a claim."""
        # Extract primary entities from the claim text
        primary_entities = self._extract_primary_entities(text)
        
        # Extract relationship from claim
        relationship = self._extract_relationship(text)
        if not relationship:
            return None
        
        source, target, rel_type = relationship
        
        # First, look for INFERRED (graph-based) relationship evidence
        for e in evidence_list:
            if e.provenance_status == "INFERRED":
                relationships = e.relationships
                for rel in relationships:
                    rel_lower = rel.lower()
                    # Check if this relationship connects two primary entities
                    for i, entity1 in enumerate(primary_entities):
                        for entity2 in primary_entities[i+1:]:
                            if entity1.lower() in rel_lower and entity2.lower() in rel_lower:
                                status_str = e.provenance_status or "UNKNOWN"
                                try:
                                    return EvidenceStatus(status_str)
                                except ValueError:
                                    return EvidenceStatus.UNKNOWN
                
                # Also check content for relationship
                content = e.content.lower()
                if rel_type == "calls" and ("call" in content or "invoke" in content):
                    if source.lower() in content and target.lower() in content:
                        return EvidenceStatus.INFERRED
                if rel_type == "depends" and ("depend" in content or "import" in content):
                    if source.lower() in content and target.lower() in content:
                        return EvidenceStatus.INFERRED
                if rel_type == "uses" and "use" in content:
                    if source.lower() in content and target.lower() in content:
                        return EvidenceStatus.INFERRED
        
        # If no INFERRED relationship found, look for VERIFIED relationship evidence
        for e in evidence_list:
            relationships = e.relationships
            for rel in relationships:
                rel_lower = rel.lower()
                # Check if this relationship connects two primary entities
                for i, entity1 in enumerate(primary_entities):
                    for entity2 in primary_entities[i+1:]:
                        if entity1.lower() in rel_lower and entity2.lower() in rel_lower:
                            status_str = e.provenance_status or "UNKNOWN"
                            try:
                                return EvidenceStatus(status_str)
                            except ValueError:
                                return EvidenceStatus.UNKNOWN
            
            # Also check content for relationship
            content = e.content.lower()
            if rel_type == "calls" and ("call" in content or "invoke" in content):
                if source.lower() in content and target.lower() in content:
                    return EvidenceStatus.VERIFIED
            if rel_type == "depends" and ("depend" in content or "import" in content):
                if source.lower() in content and target.lower() in content:
                    return EvidenceStatus.VERIFIED
            if rel_type == "uses" and "use" in content:
                if source.lower() in content and target.lower() in content:
                    return EvidenceStatus.VERIFIED
        
        return None
    
    def _determine_provenance(self, evidence_list: List[Evidence]) -> EvidenceStatus:
        """Determine max provenance from evidence list."""
        provenance_order = {
            EvidenceStatus.VERIFIED: 4,
            EvidenceStatus.INFERRED: 3,
            EvidenceStatus.WEAK: 2,
            EvidenceStatus.UNKNOWN: 1
        }
        
        max_status = EvidenceStatus.UNKNOWN
        max_order = 0
        
        for e in evidence_list:
            status_str = e.provenance_status or "UNKNOWN"
            try:
                status = EvidenceStatus(status_str)
            except ValueError:
                status = EvidenceStatus.UNKNOWN
            
            order = provenance_order.get(status, 0)
            if order > max_order:
                max_order = order
                max_status = status
        
        return max_status
    
    def _check_content_support(self, text: str, evidence_list: List[Evidence]) -> Tuple[bool, str]:
        """Check if claim content is supported by evidence content."""
        if not evidence_list:
            return False, "No evidence provided"
        
        # Extract key terms from claim
        claim_terms = self._extract_key_terms(text)
        
        if not claim_terms:
            return True, "No specific terms to verify"
        
        # Identify primary entity terms (class names, method names, etc.) that MUST be present
        primary_entities = self._extract_primary_entities(text)
        
        # Determine max provenance
        max_provenance = self._determine_provenance(evidence_list)
        
        # Helper to check if term exists in evidence (content, file, or symbol)
        def term_in_evidence(term: str, e: Evidence) -> bool:
            term_lower = term.lower()
            # Check content
            content = e.content.lower()
            pattern = r'\b' + re.escape(term_lower) + r'\b'
            if re.search(pattern, content):
                return True
            # Check file name
            if e.file and e.file != "unknown":
                file_lower = e.file.lower()
                if re.search(pattern, file_lower):
                    return True
            # Check symbol
            if e.symbol:
                symbol_lower = e.symbol.lower()
                if re.search(pattern, symbol_lower):
                    return True
            return False
        
        # PRIMARY CHECK: All primary entities must be found in evidence
        missing_primary = []
        for entity in primary_entities:
            found = False
            # First try exact match in any single evidence
            for e in evidence_list:
                if term_in_evidence(entity, e):
                    found = True
                    break
            
            # For method calls (Class.method), check across ALL evidence
            if '.' in entity and not found:
                class_part, method_part = entity.split('.', 1)
                class_found = False
                method_found = False
                for e in evidence_list:
                    # Check file name for class
                    if e.file and e.file != "unknown":
                        class_pattern = r'\b' + re.escape(class_part.lower()) + r'\b'
                        if re.search(class_pattern, e.file.lower()):
                            class_found = True
                    # Check content for class
                    if e.content:
                        class_pattern = r'\b' + re.escape(class_part.lower()) + r'\b'
                        if re.search(class_pattern, e.content.lower()):
                            class_found = True
                        method_pattern = r'\b' + re.escape(method_part.lower()) + r'\b'
                        if re.search(method_pattern, e.content.lower()):
                            method_found = True
                if class_found and method_found:
                    found = True
            
            # For HTTP endpoints, check for mapping annotations with path
            if ' ' in entity and entity.split(' ')[0].upper() in ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS'] and not found:
                method, path = entity.split(' ', 1)
                for e in evidence_list:
                    if e.content:
                        # Check for @GetMapping('/path') or @RequestMapping(method=GET, path='/path')
                        http_pattern = r'@' + method.lower() + r'Mapping'
                        if re.search(http_pattern, e.content, ):
                            # Match path in annotation - handle optional leading / in annotation
                            path_to_match = re.escape(path.strip('/'))
                            path_pattern = r'@' + method.lower() + r'Mapping\s*\(\s*["\']/?' + path_to_match + r'["\')]'
                            if re.search(path_pattern, e.content, ):
                                found = True
                                break
                            # Path not in annotation - don't match
            
            if not found:
                missing_primary.append(entity)
        
        # Find primary entities that WERE found in evidence
        found_primary = [e for e in primary_entities if e not in missing_primary]
        
        if not found_primary:
            return False, f"Primary entities not found in evidence: {missing_primary}"
        
        # If some primary entities are missing, note them but continue validation
        # with provenance based on found primary entities
        if missing_primary:
            # We'll note missing entities but continue validation
            pass
        
        # Secondary check: general term coverage
        if max_provenance == EvidenceStatus.VERIFIED:
            # Check each term against evidence (content, file, symbol)
            missing_terms = []
            for term in claim_terms:
                found = False
                for e in evidence_list:
                    if term_in_evidence(term, e):
                        found = True
                        break
                if not found:
                    missing_terms.append(term)
            
            # If all terms found, supported
            if not missing_terms:
                return True, "All terms found in VERIFIED evidence"
            
            # For specific assertions (many terms or specific patterns), reject if terms missing
            specific_patterns = [
                r'\b\d+\s*(fields?|methods?|columns?|tables?)\b',  # "50 fields"
                r'\b(has|contains?|includes?)\s+\w+',  # "has email field"
                r'\b(creates?|deletes?|removes?|updates?|reads?|writes?|queries?|finds?|gets?|lists?|saves?|handles?|stores?)\s+\w+',  # action verbs
                r'\b(calls?|invokes?|depends?)\s+\w+',  # "calls UserRepository"
                r'\bstored?\s+in\s+the\s+[\'"]?\w+[\'"]?\s+table',  # "stored in the 'accounts' table"
                r'\btable\s+[\'"]?\w+[\'"]?',  # "table 'accounts'"
            ]
            
            is_specific = any(re.search(p, text, ) for p in specific_patterns)
            
            if is_specific:
                # For specific assertions, only check non-primary-entity terms
                # Primary entities and their components have already been validated
                non_primary_missing = []
                for t in missing_terms:
                    if t in primary_entities:
                        continue  # Primary entity already validated
                    # Check if term is a component of a validated primary entity
                    is_component = False
                    for pe in primary_entities:
                        if t in pe and (pe.startswith(t + " ") or pe.startswith(t + ".") or pe.endswith(" " + t) or pe.endswith("." + t)):
                            is_component = True
                            break
                    if not is_component:
                        non_primary_missing.append(t)
                if non_primary_missing:
                    return False, f"Specific assertion not fully supported. Missing: {non_primary_missing}"
            
            # For general claims with VERIFIED evidence, allow if at least some terms found
            found_count = len(claim_terms) - len(missing_terms)
            if found_count >= max(1, len(claim_terms) // 2):
                return True, f"General claim with VERIFIED evidence: {found_count}/{len(claim_terms)} terms found"
            
            return False, f"Too many missing terms: {missing_terms}"
        
        # For INFERRED - allow reasonable inferences from graph relationships
        if max_provenance == EvidenceStatus.INFERRED:
            missing_terms = []
            for term in claim_terms:
                # Skip terms that are components of primary entities (already validated)
                is_component = False
                for pe in primary_entities:
                    if term in pe and (pe.startswith(term + " ") or pe.startswith(term + ".") or pe.endswith(" " + term) or pe.endswith("." + term)):
                        is_component = True
                        break
                if is_component:
                    continue
                
                # Skip tech terms
                if term.upper() in {"JPA", "SQL", "ORM", "API", "REST", "HTTP", "JSON", "XML", "HTML", "CSS",
                      "JS", "TS", "DB", "SQL", "NOSQL", "CRUD", "DI", "IOC", "AOP", "MVC",
                      "SPRING", "HIBERNATE", "DJANGO", "FLASK", "FASTAPI", "EXPRESS", "NESTJS",
                      "REACT", "VUE", "ANGULAR", "NEXTJS", "NEXT", "NUXT", "SVELTE",
                      "POSTGRESQL", "MYSQL", "MONGODB", "REDIS", "SQLITE", "ORACLE",
                      "KAFKA", "RABBITMQ", "REDIS", "ELASTICSEARCH", "PROMETHEUS", "GRAFANA",
                      "DOCKER", "KUBERNETES", "K8S", "AWS", "GCP", "AZURE", "CI", "CD",
                      "GRADLE", "MAVEN", "NPM", "YARN", "PNPM", "WEBPACK", "VITE", "TYPESCRIPT",
                      "JAVASCRIPT", "PYTHON", "JAVA", "GO", "RUST", "CSHARP", "DOTNET",
                      "DATA", "VERIFIED", "ANNOTATION", "REPOSITORY", "SERVICE", "CONTROLLER",
                      "ENTITY", "MODEL", "INTERFACE", "EXTENDS", "IMPLEMENTS"}:
                    continue
                
                found = False
                for e in evidence_list:
                    if term_in_evidence(term, e):
                        found = True
                        break
                if not found:
                    missing_terms.append(term)
            
            # If all terms found, supported
            if not missing_terms:
                return True, "All terms found in INFERRED evidence"
            
            # For INFERRED, allow if majority of terms found (reasonable inference)
            found_count = len(claim_terms) - len(missing_terms)
            if found_count >= max(1, len(claim_terms) // 2):
                return True, f"Reasonable inference from graph: {found_count}/{len(claim_terms)} terms found"
            
            return False, f"Too many missing terms for inference: {missing_terms}"
        
        # For WEAK/UNKNOWN, require stricter matching with word boundaries
        tech_terms_skip = {"JPA", "SQL", "ORM", "API", "REST", "HTTP", "JSON", "XML", "HTML", "CSS",
                      "JS", "TS", "DB", "SQL", "NOSQL", "CRUD", "DI", "IOC", "AOP", "MVC",
                      "FRAMEWORK", "LIBRARY", "DRIVER", "DIALECT", "CONNECTION", "POOL",
                      "TRANSACTION", "REPOSITORY", "SERVICE", "CONTROLLER",
                      "ENTITY", "MODEL", "INTERFACE", "EXTENDS", "IMPLEMENTS",
                      "ANNOTATION", "CONFIGURATION", "PROPERTY", "BEAN", "COMPONENT",
                      "AUTOWIRED", "QUALIFIER", "VALUE", "INJECT", "NAMED",
                      "DATA", "VERIFIED", "VALIDATED", "AUDITED"}
        
        for term in claim_terms:
            # Skip tech terms
            if term.upper() in tech_terms_skip:
                continue
            
            # Skip primary entities (they were already validated in primary check)
            if term in primary_entities:
                continue
            
            found = False
            for e in evidence_list:
                if term_in_evidence(term, e):
                    found = True
                    break
            
            if not found:
                return False, f"Term '{term}' not found in evidence"
        
        return True, "All key terms found in evidence"
    
    def _extract_primary_entities(self, text: str) -> List[str]:
        """Extract primary entities (class names, method names, etc.) that MUST be present in evidence."""
        entities = []
        
        # Capitalized words (class names, type names) - but exclude HTTP methods that are part of endpoints
        # First find all endpoints to know which HTTP methods are used in context
        endpoint_methods = set()
        endpoint_matches = re.finditer(r'\b(?:GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9/{}]+', text)
        for match in endpoint_matches:
            endpoint = match.group(0)
            method = endpoint.split(' ')[0]
            endpoint_methods.add(method)
        
        capitalized = re.findall(r'\b[A-Z][a-zA-Z0-9]*\b', text)
        # Filter out HTTP methods that appear in endpoints
        capitalized = [c for c in capitalized if c not in endpoint_methods]
        entities.extend(capitalized)
        
        # CamelCase method/field names
        camel_case = re.findall(r'\b[a-z]+(?:[A-Z][a-z0-9]+)+\b', text)
        entities.extend(camel_case)
        
        # Method calls (Class.method)
        method_calls = re.findall(r'\b([A-Z][a-zA-Z0-9]*)\.\w+', text)
        entities.extend(method_calls)
        
        # File paths
        file_paths = re.findall(r'[\w/.-]+\.\w+', text)
        entities.extend(file_paths)
        
        # Endpoints - use non-capturing group to get full match
        endpoint_matches = re.finditer(r'\b(?:GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9/{}]+', text)
        for match in endpoint_matches:
            entities.append(match.group(0))
        
        # Filter out common words, technology/framework terms, and deduplicate
        stop_words = {"The", "This", "That", "It", "Is", "Are", "Was", "Were", "Has", "Have", "Had",
                      "And", "Or", "But", "In", "On", "At", "To", "For", "Of", "With", "with", "By",
                      "A", "An", "As", "Be", "Been", "Will", "Would", "Could", "Should", "May",
                      "Must", "Can", "Its", "Their", "There", "Here", "Where", "When", "What",
                      "How", "Why", "Who", "Which", "From", "Into", "Over", "Under", "About",
                      "Handles", "Creates", "Deletes", "Updates", "Reads", "Writes", "Queries",
                      "Finds", "Gets", "Lists", "Saves", "Calls", "Invokes", "Depends", "Uses"}
        
        # Technology/framework terms that are categories, not specific entities
        tech_terms = {"JPA", "SQL", "ORM", "API", "REST", "HTTP", "JSON", "XML", "HTML", "CSS",
                      "JS", "TS", "DB", "SQL", "NOSQL", "CRUD", "DI", "IOC", "AOP", "MVC",
                      "FRAMEWORK", "LIBRARY", "DRIVER", "DIALECT", "CONNECTION", "POOL",
                      "TRANSACTION", "REPOSITORY", "SERVICE", "CONTROLLER",
                      "ENTITY", "MODEL", "INTERFACE", "EXTENDS", "IMPLEMENTS",
                      "ANNOTATION", "CONFIGURATION", "PROPERTY", "BEAN", "COMPONENT",
                      "AUTOWIRED", "QUALIFIER", "VALUE", "INJECT", "NAMED",
                      "DATA", "VERIFIED", "VALIDATED", "AUDITED"}
        
        # Deduplicate while preserving order
        seen = set()
        unique_entities = []
        for e in entities:
            if e not in stop_words and e.upper() not in tech_terms and len(e) > 1 and e not in seen:
                seen.add(e)
                unique_entities.append(e)
        
        return unique_entities
    
    def _extract_key_terms(self, text: str) -> List[str]:
        """Extract key technical terms from claim text."""
        terms = []
        
        # Find endpoints first to identify HTTP methods in context
        endpoint_methods = set()
        endpoint_matches = list(re.finditer(r'\b(?:GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9/{}]+', text))
        for match in endpoint_matches:
            endpoint = match.group(0)
            method = endpoint.split(' ')[0]
            endpoint_methods.add(method)
            terms.append(endpoint)
        
        # Extract capitalized words (likely class/function names)
        capitalized = re.findall(r'\b[A-Z][a-zA-Z0-9]*\b', text)
        # Filter out HTTP methods that appear in endpoints
        capitalized = [c for c in capitalized if c not in endpoint_methods]
        terms.extend(capitalized)
        
        # Extract technical terms from patterns
        for category, pattern in self.TECH_CLAIM_PATTERNS.items():
            if category == "endpoint":
                continue  # Skip endpoint pattern - handled separately
            matches = re.findall(pattern, text, )
            terms.extend(matches)
        
        # Extract file paths
        file_paths = re.findall(r'[\w/.-]+\.\w+', text)
        terms.extend(file_paths)
        
        # Extract action verbs that indicate specific behavior
        action_verbs = re.findall(r'\b(creates?|deletes?|removes?|updates?|reads?|writes?|queries?|finds?|gets?|lists?|saves?)\b', text, )
        terms.extend(action_verbs)
        
        # Extract specific assertion keywords
        assertion_keywords = re.findall(r'\b(has|contains?|includes?|with|without)\b', text, )
        terms.extend(assertion_keywords)
        
        # Extract numbers (for specific counts like "50 fields")
        numbers = re.findall(r'\b\d+\b', text)
        terms.extend(numbers)
        
        # Extract field/column names (words after "has", "contains", etc.)
        field_names = re.findall(r'\b(?:has|contains?|includes?|with)\s+(\w+)', text, )
        terms.extend(field_names)
        
        # Extract specific field/column names (lowercase words that look like fields)
        field_like = re.findall(r'\b([a-z]+(?:[A-Z][a-z]+)+)\b', text)  # camelCase
        # Also extract class names from method calls (Class.method -> Class)
        method_calls = re.findall(r'\b([A-Z][a-zA-Z0-9]*)\.\w+', text)
        terms.extend(method_calls)
        terms.extend(field_like)
        
        # Filter out common words
        stop_words = {"The", "This", "That", "It", "Is", "Are", "Was", "Were", "Has", "Have", "Had",
                      "And", "Or", "But", "In", "On", "At", "To", "For", "Of", "With", "with", "By",
                      "A", "An", "As", "Be", "Been", "Will", "Would", "Could", "Should", "May",
                      "Must", "Can", "Its", "Their", "There", "Here", "Where", "When", "What",
                      "How", "Why", "Who", "Which", "From", "Into", "Over", "Under", "About"}
        
        return [t for t in terms if t not in stop_words and len(t) > 1]
    
    @staticmethod
    def _term_in_evidence_static(term: str, e: Evidence) -> bool:
        """Static version of term_in_evidence for use in static context."""
        term_lower = term.lower()
        pattern = r'\b' + re.escape(term_lower) + r'\b'
        if e.content:
            content = e.content.lower()
            if re.search(pattern, content):
                return True
        if e.file and e.file != "unknown":
            file_lower = e.file.lower()
            if re.search(pattern, file_lower):
                return True
        if e.symbol:
            symbol_lower = e.symbol.lower()
            if re.search(pattern, symbol_lower):
                return True
        
        # Handle compound entities: Class.method, GET /path
        if '.' in term:
            class_part, method_part = term.split('.', 1)
            class_found = False
            method_found = False
            if e.file and e.file != "unknown":
                class_pattern = r'\b' + re.escape(class_part.lower()) + r'\b'
                if re.search(class_pattern, e.file.lower()):
                    class_found = True
            if e.content:
                method_pattern = r'\b' + re.escape(method_part.lower()) + r'\b'
                if re.search(method_pattern, e.content.lower()):
                    method_found = True
            if class_found and method_found:
                return True
        
        # Handle HTTP endpoints: GET /path
        if ' ' in term:
            parts = term.split(' ', 1)
            if parts[0].upper() in ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD', 'OPTIONS']:
                method, path = parts[0], parts[1]
                if e.content:
                    http_pattern = r'@' + method.lower() + r'Mapping'
                    if re.search(http_pattern, e.content, re.IGNORECASE):
                        # Match path in annotation - handle optional leading / in annotation
                        path_to_match = re.escape(path.strip('/'))
                        path_pattern = r'@' + method.lower() + r'Mapping\s*\(\s*["\']/?' + path_to_match + r'["\')]'
                        if re.search(path_pattern, e.content, re.IGNORECASE):
                            return True
        return False
    
    def _verify_relationship(
        self,
        text: str,
        evidence_list: List[Evidence],
        refs: List[EvidenceRef]
    ) -> Tuple[bool, str]:
        """Verify if a claimed relationship exists in evidence."""
        # Extract source and target from claim
        relationship = self._extract_relationship(text)
        if not relationship:
            return False, "Could not extract relationship from claim"
        
        source, target, rel_type = relationship
        
        # Check evidence for this relationship
        for e in evidence_list:
            content = e.content.lower()
            relationships = e.relationships
            
            # Check relationships field
            for rel in relationships:
                rel_lower = rel.lower()
                if source.lower() in rel_lower and target.lower() in rel_lower:
                    return True, f"Found relationship in evidence: {rel}"
            
            # Check content for relationship keywords
            if rel_type == "calls" and ("call" in content or "invoke" in content):
                if source.lower() in content and target.lower() in content:
                    return True, f"Found call relationship in content"
            
            if rel_type == "depends" and ("depend" in content or "import" in content):
                if source.lower() in content and target.lower() in content:
                    return True, f"Found dependency relationship in content"
        
        return False, f"No evidence for {source} {rel_type} {target}"
    
    def _extract_relationship(self, text: str) -> Optional[Tuple[str, str, str]]:
        """Extract (source, target, type) from relationship claim."""
        # Common English words that should not be treated as code entities
        common_words = {"which", "that", "who", "this", "the", "it", "he", "she", "they", 
                        "we", "you", "i", "a", "an", "the", "and", "or", "but", "if",
                        "then", "else", "when", "where", "how", "why", "what"}
        
        # Pattern: X calls Y (X must be code-like: PascalCase, camelCase, or with dots, not common words)
        call_match = re.search(r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+(?:which\s+)?(?i:calls?|invokes?)\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)', text)
        if call_match:
            source = call_match.group(1)
            if source.lower() not in common_words:
                return (call_match.group(1), call_match.group(2), "calls")
        
        # Pattern: X depends on Y
        dep_match = re.search(r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+depends?\s+on\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)', text, re.IGNORECASE)
        if dep_match:
            source = dep_match.group(1)
            if source.lower() not in common_words:
                return (dep_match.group(1), dep_match.group(2), "depends")
        
        # Pattern: X uses Y
        uses_match = re.search(r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s+uses?\s+([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)', text, re.IGNORECASE)
        if uses_match:
            source = uses_match.group(1)
            if source.lower() not in common_words:
                return (uses_match.group(1), uses_match.group(2), "uses")
        
        # Pattern: X → Y
        arrow_match = re.search(r'([A-Za-z_][A-Za-z0-9_]*[A-Z][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\s*→\s*([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)', text)
        if arrow_match:
            source = arrow_match.group(1)
            if source.lower() not in common_words:
                return (arrow_match.group(1), arrow_match.group(2), "calls")
        
        return None
    def _compute_overall_confidence(
        self,
        claims: List[ValidatedClaim],
        evidence_pack: EvidencePackContext
    ) -> float:
        """Compute overall confidence from validated claims."""
        if not claims:
            return 0.0
        
        # Weight by claim confidence and provenance
        total_weight = 0.0
        weighted_sum = 0.0
        
        provenance_weights = {
            EvidenceStatus.VERIFIED: 1.0,
            EvidenceStatus.INFERRED: 0.8,
            EvidenceStatus.WEAK: 0.5,
            EvidenceStatus.UNKNOWN: 0.1
        }
        
        for claim in claims:
            weight = provenance_weights.get(claim.provenance, 0.1)
            if claim.validated:
                weighted_sum += claim.confidence * weight
            total_weight += weight
        
        if total_weight == 0:
            return 0.0
        
        base_confidence = weighted_sum / total_weight
        
        # Boost if evidence pack has high VERIFIED count
        verified_ratio = evidence_pack.pack.verified_count / max(1, evidence_pack.pack.total_evidence)
        boost = verified_ratio * 0.1
        
        return min(1.0, base_confidence + boost)


def validate_claims(
    answer: str,
    claims: List[Dict[str, Any]],
    evidence_pack: EvidencePackContext,
    gated_evidence: List[Evidence],
    *,
    file_line_counts: Optional[Dict[str, int]] = None,
    expected_repo_id: Optional[str] = None,
    expected_commit_sha: Optional[str] = None,
) -> ValidationResult:
    """Convenience function to validate claims."""
    validator = DeterministicClaimValidator()
    return validator.validate(
        answer,
        claims,
        evidence_pack,
        gated_evidence,
        file_line_counts=file_line_counts,
        expected_repo_id=expected_repo_id,
        expected_commit_sha=expected_commit_sha,
    )