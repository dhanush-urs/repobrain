"""
agents/v2/security_agent.py — Agent 6

Scans File.content for concrete security issues using regex patterns.
Every finding includes file + line + snippet evidence.

RULE: Never invent a vulnerability. Only report findings with
direct evidence from file content stored in the DB.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.file import File
from app.parsers.file_classifier import classify_source_role

logger = logging.getLogger(__name__)

SeverityLevel = Literal["critical", "high", "medium", "low", "info"]


@dataclass
class SecurityPattern:
    name: str
    pattern: re.Pattern
    severity: SeverityLevel
    reason: str
    recommendation: str
    impact: str
    tags: list[str]
    # If True, skip test files and vendor dirs
    skip_tests: bool = True
    # Minimum match length to avoid false positives
    min_match_len: int = 0
    # Negative lookahead patterns — skip if line matches any of these
    allowlist_patterns: list[str] | None = None
    # Must have one of these strings in the same line or immediately surrounding
    require_patterns: list[str] | None = None


_SECURITY_PATTERNS: list[SecurityPattern] = [
    # ── Critical: Hardcoded secrets ──────────────────────────────────────────
    SecurityPattern(
        name="Hardcoded password",
        pattern=re.compile(
            r'\b(?:password|passwd|pwd)\s*=\s*["\']([^"\']{6,})["\']',
            re.IGNORECASE,
        ),
        severity="critical",
        reason="Password literal assigned to a variable (static inference — verify if placeholder or real credential)",
        recommendation="Move to environment variable: `os.environ.get('DB_PASSWORD')` or a secrets manager",
        impact="Credential exposure in version control — attackers can access the system with this password",
        tags=["security", "hardcoded-secret", "credential", "static-inferred"],
        allowlist_patterns=[
            "os.environ", "getenv", "process.env", "settings.", "config.",
            "placeholder", "example", "changeme", "your_", "dummy", "fake",
            "mock", "field(", ": str =", "<", "${", "none", "null", "test",
            "secret_key", "env(",
        ],
    ),
    SecurityPattern(
        name="Hardcoded API key",
        pattern=re.compile(
            r'\b(?:api_key|apikey|api_secret|secret_key|access_token|auth_token)\s*=\s*["\']([A-Za-z0-9+/=_\-]{12,})["\']',
            re.IGNORECASE,
        ),
        severity="critical",
        reason="API key or secret literal assigned to a variable (static inference — verify if real secret)",
        recommendation="Use environment variables or a secrets manager. Never commit API keys to version control.",
        impact="Full API access for any attacker who reads this file from the repository",
        tags=["security", "hardcoded-secret", "api-key", "static-inferred"],
        allowlist_patterns=[
            "os.environ", "getenv", "process.env", "settings.", "config.",
            "your_", "YOUR_", "placeholder", "example", "changeme", "dummy",
            "fake", "mock", "field(", ": str =", "replace_", "enter_", "xxx",
            "sk-...", "sk_test", "pk_test",
        ],
    ),
    SecurityPattern(
        name="Hardcoded JWT secret",
        pattern=re.compile(
            r'\b(?:jwt_secret|jwt_key|jwt_private_key|SECRET_KEY)\s*=\s*["\']([^"\']{8,})["\']',
            re.IGNORECASE,
        ),
        severity="critical",
        reason="JWT signing secret hardcoded — all tokens can be forged (static inference)",
        recommendation="Load from environment: `SECRET_KEY = os.environ['JWT_SECRET']`",
        impact="An attacker can forge any JWT token and impersonate any user",
        tags=["security", "hardcoded-secret", "jwt", "static-inferred"],
        allowlist_patterns=[
            "os.environ", "getenv", "process.env", "settings.", "config.",
            "placeholder", "example", "changeme", "your_", "dummy", "field(",
        ],
    ),

    # ── High: Auth/authz issues ───────────────────────────────────────────────
    SecurityPattern(
        name="DEBUG mode enabled",
        pattern=re.compile(r'DEBUG\s*=\s*True', re.IGNORECASE),
        severity="high",
        reason="DEBUG=True enables detailed error pages that expose stack traces and configuration",
        recommendation="Set `DEBUG = os.environ.get('DEBUG', 'False') == 'True'`",
        impact="Stack traces, environment variables, and internal paths exposed to users in error responses",
        tags=["security", "debug-mode"],
        allowlist_patterns=["#", "os.environ", "getenv", "os.getenv"],
    ),
    SecurityPattern(
        name="CORS allow all origins",
        pattern=re.compile(
            r'(?:allow_origins|origins)\s*=\s*\[?\s*["\*]["\*]?\s*\]?',
            re.IGNORECASE,
        ),
        severity="high",
        reason="CORS wildcard allows any origin to make authenticated requests",
        recommendation="Specify explicit allowed origins: `allow_origins=['https://yourdomain.com']`",
        impact="Cross-origin attacks from any website can access this API with user credentials",
        tags=["security", "cors"],
        allowlist_patterns=["#", "localhost", "127.0.0.1"],
    ),
    SecurityPattern(
        name="SQL string interpolation",
        pattern=re.compile(
            r'(?:execute|query|raw)\s*\(\s*f["\']|(?:execute|query|raw)\s*\(\s*["\'][^"\']*%s.*%\s*\(',
            re.IGNORECASE,
        ),
        severity="high",
        reason="SQL query built with string interpolation or % formatting — SQL injection risk",
        recommendation="Use parameterized queries: `session.execute(text('SELECT...'), {'id': user_id})`",
        impact="SQL injection — attacker can read, modify, or delete any database record",
        tags=["security", "sql-injection"],
    ),
    SecurityPattern(
        name="Shell injection risk (os.system)",
        pattern=re.compile(r'os\.system\s*\(|subprocess\.(?:call|run|Popen)\s*\([^)]*shell\s*=\s*True'),
        severity="high",
        reason="Shell command execution with potential for injection if user input reaches here",
        recommendation="Avoid `shell=True`. Pass commands as a list: `subprocess.run(['cmd', arg])`",
        impact="Command injection if any user-controlled data reaches this call",
        tags=["security", "shell-injection", "command-injection"],
        skip_tests=False,
    ),

    # ── Medium: Auth weaknesses ───────────────────────────────────────────────
    SecurityPattern(
        name="JWT with no expiry",
        pattern=re.compile(r'jwt\.encode\s*\([^)]*\)', re.DOTALL),
        severity="medium",
        reason="JWT creation detected — verify that expiry (`exp`) claim is set",
        recommendation="Always include `exp` in JWT payload: `{'sub': user_id, 'exp': datetime.utcnow() + timedelta(hours=1)}`",
        impact="Without expiry, stolen tokens are valid forever",
        tags=["security", "jwt", "auth"],
        allowlist_patterns=["exp", "expires", "expiry"],
    ),
    SecurityPattern(
        name="Password comparison with == (timing attack)",
        pattern=re.compile(r'(?:password|passwd)\s*==\s*|==\s*(?:password|passwd)'),
        severity="medium",
        reason="Direct string comparison of passwords is vulnerable to timing attacks",
        recommendation="Use `hmac.compare_digest()` or `bcrypt.checkpw()` for secure comparison",
        impact="Timing attack could allow an attacker to guess passwords character by character",
        tags=["security", "timing-attack", "auth"],
        allowlist_patterns=["#", "check", "verify", "hash", "bcrypt", "argon"],
    ),
    SecurityPattern(
        name="Insecure hash (MD5/SHA1 for passwords)",
        pattern=re.compile(r'hashlib\.(md5|sha1)\s*\(|\b(?:md5|sha1)\s*\('),
        severity="medium",
        reason="MD5/SHA1 are cryptographically broken and unsuitable for password hashing",
        recommendation="Use `bcrypt`, `argon2`, or `scrypt` for password hashing; SHA-256 for security integrity checks.",
        impact="Hashed passwords can be reversed rapidly with rainbow tables or GPU cracking",
        tags=["security", "weak-hash", "crypto", "password-hashing"],
    ),
    SecurityPattern(
        name="Sensitive data in URL",
        pattern=re.compile(r'(?:password|token|secret|api_key|apikey)=[A-Za-z0-9_\-./+]{8,}', re.IGNORECASE),
        severity="medium",
        reason="Literal sensitive parameter value appears in a URL — may leak in server logs and browser history",
        recommendation="Use request headers or POST body for sensitive data, never URL parameters",
        impact="Credentials leak into access logs, browser history, and referrer headers",
        tags=["security", "sensitive-url", "credential-leak", "static-inferred"],
        require_patterns=["http://", "https://"],
        allowlist_patterns=[
            "{", "}", "${", "%s", "%(", "example", "placeholder", "your_", "YOUR_",
            "xxx", "<", ">", "localhost", "127.0.0.1", "dummy", "sample", "key=",
            "key=your", "api_key=your", "token=your",
        ],
    ),

    # ── Low: Information exposure ──────────────────────────────────────────────
    SecurityPattern(
        name="Sensitive data in log statement",
        pattern=re.compile(
            r'(?:logger|logging|log|console)\.[a-z]+\s*\([^)]*(?:password|token|secret|api_key)[^)]*\)',
            re.IGNORECASE,
        ),
        severity="low",
        reason="Sensitive variable name appears in a log statement",
        recommendation="Mask or redact sensitive values before logging",
        impact="Sensitive data visible in log files, log aggregation services, or log monitoring dashboards",
        tags=["security", "info-exposure", "logging"],
    ),
    SecurityPattern(
        name="Exception details exposed in HTTP response",
        pattern=re.compile(
            r'return\s+(?:jsonify|JSONResponse|Response)\s*\([^)]*(?:str\(e\)|traceback|exception)[^)]*\)',
            re.IGNORECASE,
        ),
        severity="low",
        reason="Exception details included in API response — exposes internal implementation",
        recommendation="Return a generic error message to clients; log the full exception server-side",
        impact="Internal paths, library versions, and error details visible to API consumers",
        tags=["security", "info-exposure", "error-handling"],
    ),
]


_PASSWORD_CONTEXT_RE = re.compile(
    r'\b(?:password|passwd|pwd|passphrase|credential|auth_hash|user_hash|pbkdf|login|signin|salt)\b',
    re.IGNORECASE,
)
_BENIGN_HASH_CONTEXT_RE = re.compile(
    r'\b(?:content_hash|contenthash|checksum|etag|cache_key|cachekey|dedup|dedupe|'
    r'fingerprint|file_hash|snippet|url_hash|doc_hash|id_hash|hash_id|digest|'
    r'hexdigest|content_snippet|norm_url|blob_hash|chunk_hash|key_hash|slug|cache)\b',
    re.IGNORECASE,
)
_REDACT_SECRET_RE = re.compile(
    r'((?:password|passwd|pwd|api_key|apikey|api_secret|secret_key|access_token|'
    r'auth_token|jwt_secret|jwt_key|jwt_private_key|SECRET_KEY)\s*=\s*["\'])([^"\']+)(["\'])',
    re.IGNORECASE,
)
_REDACT_URL_SECRET_RE = re.compile(
    r'((?:password|token|secret|api_key|apikey)=)([^&\s"\']+)',
    re.IGNORECASE,
)


def _redact_excerpt(text: str) -> str:
    redacted = _REDACT_SECRET_RE.sub(r'\1<REDACTED>\3', text)
    redacted = _REDACT_URL_SECRET_RE.sub(r'\1<REDACTED>', redacted)
    return redacted


def _get_snippet(content: str, line_num: int, context: int = 1) -> str:
    """Extract a redacted snippet around line_num (1-indexed) with context lines."""
    lines = content.splitlines()
    start = max(0, line_num - context - 1)
    end = min(len(lines), line_num + context)
    return _redact_excerpt("\n".join(lines[start:end])[:300])


def _get_context_window(lines: list[str], line_num: int, radius: int = 3) -> str:
    start = max(0, line_num - radius - 1)
    end = min(len(lines), line_num + radius)
    return "\n".join(lines[start:end])


def _is_comment_line(line: str, ext: str) -> bool:
    s = line.lstrip()
    if ext in {".py", ".sh", ".rb", ".toml", ".yml", ".yaml", ".env"}:
        return s.startswith("#")
    return s.startswith("//") or s.startswith("/*") or s.startswith("*")


def _is_url_literal_secret(line: str) -> bool:
    """Reject schema/placeholder/variable-concatenation lines that merely mention key= or token=."""
    if re.search(r'(?:os\.environ|os\.getenv|process\.env|settings\.|config\.|self\.|params\[|kwargs)', line, re.I):
        return False
    if re.search(r'^\s*["\']?(?:https?://[^\s"\']*?\b(?:password|token|secret|api_key|apikey)=[A-Za-z0-9_\-]{10,})', line, re.I):
        return True
    # Also catch URL string literals assigned or passed inside quotes
    m = re.search(r'["\'](https?://[^"\']+)["\']', line, re.I)
    if not m:
        return False
    url = m.group(1)
    return bool(re.search(r'\b(?:password|token|secret|api_key|apikey)=[A-Za-z0-9_\-]{10,}', url, re.I))


class SecurityAgent:
    """
    Agent 6 — Security Agent.
    Scans File.content for concrete security issues.
    Never invents findings — all are backed by regex match in actual file content.
    """

    AGENT_NAME = "security"

    def run(self, repo_id: str, db: Session) -> dict:
        """Analyze repository for security vulnerabilities and risks."""
        logger.info(f"[SecurityAgent] Starting analysis for repo {repo_id}")
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"SecurityAgent failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME, "findings": []}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        import time
        t_start = time.time()

        # Query code/config files with content, skipping vendor/generated
        valid_exts = [
            ".py", ".ts", ".js", ".go", ".rs", ".java", ".env", ".sh",
            ".rb", ".php", ".cs", ".toml", ".yml", ".yaml", ".json"
        ]
        files = db.execute(
            select(File)
            .where(
                File.repository_id == repo_id,
                File.content.isnot(None),
                File.is_vendor.is_(False),
                File.is_generated.is_(False),
                File.extension.in_(valid_exts),
            )
            .limit(600)
        ).scalars().all()

        findings: list[Finding] = []
        scan_count = 0
        skipped_count = 0
        benign_hash_skipped = 0

        for f in files:
            # Time-budget check (don't lock up for more than 8 seconds)
            if time.time() - t_start > 8.0:
                break

            if not f.content:
                skipped_count += 1
                continue

            # Only scan executable production source, config, build, and scripts.
            # Never scan docs, logs, data/run JSON artifacts, examples, or fixtures.
            role = classify_source_role(f.path)
            if role not in ("production", "config", "build", "script"):
                skipped_count += 1
                continue
            if role in ("config", "build") and f.extension in {".json", ".toml", ".yml", ".yaml"}:
                # Only scan secret assignments in config files, never arbitrary data JSONs
                bn = f.path.rsplit("/", 1)[-1].lower()
                if f.extension == ".json" and not any(k in bn for k in ("config", "settings", "env", "secret", "cred")):
                    skipped_count += 1
                    continue

            # Skip lock files or minified bundles
            if f.path.endswith((".lock", ".min.js", ".min.css", ".map")):
                skipped_count += 1
                continue

            scan_count += 1
            lines = f.content.splitlines()

            for sp in _SECURITY_PATTERNS:
                if sp.skip_tests and (f.is_test or role == "test"):
                    continue

                for i, line in enumerate(lines, 1):
                    if _is_comment_line(line, f.extension or ""):
                        continue

                    # Check allowlist
                    if sp.allowlist_patterns:
                        if any(al.lower() in line.lower() for al in sp.allowlist_patterns):
                            continue

                    m = sp.pattern.search(line)
                    if not m:
                        continue
                    if sp.min_match_len and len(m.group(0)) < sp.min_match_len:
                        continue

                    # Special handling for MD5/SHA1: distinguish password hashing vs benign content hashing
                    effective_name = sp.name
                    effective_severity = sp.severity
                    effective_reason = sp.reason
                    effective_tags = list(sp.tags)
                    if sp.name == "Insecure hash (MD5/SHA1 for passwords)":
                        ctx = _get_context_window(lines, i, radius=3)
                        fn_name = f.path.rsplit("/", 1)[-1].lower()
                        has_pw_ctx = bool(_PASSWORD_CONTEXT_RE.search(ctx)) or any(
                            k in fn_name for k in ("auth", "login", "pass", "cred", "user_service")
                        )
                        has_benign_ctx = bool(_BENIGN_HASH_CONTEXT_RE.search(ctx))
                        if has_benign_ctx and not has_pw_ctx:
                            benign_hash_skipped += 1
                            continue
                        if not has_pw_ctx:
                            effective_name = "Weak hash algorithm (MD5/SHA1) — verify purpose"
                            effective_severity = "info"
                            effective_reason = (
                                "MD5/SHA1 usage detected without password/authentication context. "
                                "Verify whether it is used for benign checksums/deduplication or security-sensitive hashing."
                            )
                            effective_tags = ["security", "weak-hash", "crypto", "static-inferred", "verify-purpose"]

                    if sp.name == "Sensitive data in URL" and not _is_url_literal_secret(line):
                        continue

                    # Skip harmless non-literal URL/base_url field definitions for credential rules
                    if sp.name in ("Hardcoded password", "Hardcoded API key", "Hardcoded JWT secret"):
                        val = m.group(1) if m.lastindex else ""
                        if val.startswith(("http://", "https://", "/", "{", "$", "<")):
                            continue
                        if re.search(r"^[a-z_]+(?:_[a-z_]+)+$", val) and not val.startswith(("sk_", "sk-", "pk_", "ghp_", "xox")):
                            # Likely a placeholder slug or field key (e.g. "your_api_key_here" or "default_token_name")
                            continue

                    if sp.name == "Sensitive data in log statement":
                        # Only flag if a variable/value appears interpolated or passed (not static prose like "API_KEY not set")
                        if not re.search(r'(?:f["\']|%\s*[\w(]|\.format\s*\(|,\s*[a-zA-Z_]\w*|\+\s*[a-zA-Z_]\w*|\$\{)', line):
                            continue

                    source_excerpt = _get_snippet(f.content, i)

                    # Check require_patterns within the raw snippet (before redaction)
                    if sp.require_patterns:
                        raw_start = max(0, i - 2)
                        raw_end = min(len(lines), i + 1)
                        raw_excerpt_lower = "\n".join(lines[raw_start:raw_end]).lower()
                        if not any(req.lower() in raw_excerpt_lower for req in sp.require_patterns):
                            continue

                    findings.append(Finding(
                        agent=self.AGENT_NAME,
                        finding=f"{effective_name} in `{f.path.rsplit('/',1)[-1]}`",
                        severity=effective_severity,
                        evidence=[Evidence(
                            file=f.path,
                            start_line=i,
                            end_line=i,
                            source_excerpt=source_excerpt,
                            reason=effective_reason,
                        )],
                        impact=sp.impact if effective_severity != "info" else "Low risk if strictly used for non-cryptographic checksums or cache keys.",
                        recommendation=sp.recommendation,
                        tags=effective_tags,
                    ))

        # Deduplicate: if the same pattern fires many times in the same file,
        # keep only the first 3 per file per pattern name
        deduped: list[Finding] = []
        seen_file_pattern: dict[tuple[str, str], int] = {}
        for f in findings:
            if not f.evidence:
                continue
            key = (f.evidence[0].file, f.finding.split(" in `")[0])
            count = seen_file_pattern.get(key, 0)
            if count < 3:
                deduped.append(f)
                seen_file_pattern[key] = count + 1

        if not deduped and files:
            first_path = files[0].path if files else ""
            deduped.append(Finding(
                agent=self.AGENT_NAME,
                finding="Security baseline verified",
                severity="info",
                evidence=[Evidence(
                    file=first_path,
                    start_line=1,
                    end_line=1,
                    reason=f"No hardcoded credentials, API keys, or critical vulnerabilities detected across {scan_count} scanned code files.",
                )],
                impact="Credentials and sensitive tokens follow secure configuration practices.",
                recommendation="Continue to enforce pre-commit secret scanning and environment variable usage.",
                tags=["security", "secrets", "audit"],
            ))
                
        # ── Findings (LLM Synthesis with Deterministic Fallback) ──────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Security Context:\n"
        data_context += "Regex-based vulnerability candidates:\n"
        for f in deduped[:20]:
            data_context += f"Candidate: {f.finding}\n"
            data_context += f"Severity: {f.severity}\n"
            if f.evidence:
                data_context += f"File: {f.evidence[0].file}:{f.evidence[0].start_line}\n"
                data_context += f"Snippet: {f.evidence[0].source_excerpt}\n"
            data_context += "---\n"
            
        system_prompt = (
            "You are an expert security auditor. "
            "Review the provided list of regex-based vulnerability candidates. "
            "Many of these might be false positives (e.g., test credentials, example API keys in comments, safe uses of functions). "
            "Filter out the false positives and return ONLY the true security vulnerabilities. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        verified_findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deduped
        )
        
        verified_findings.sort(key=lambda f: {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}.get(f.severity, 5))
        severity_counts = count_by_severity(verified_findings)

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "findings": [f.to_dict() for f in verified_findings[:40]],
            "findings_count": len(verified_findings),
            "severity_counts": severity_counts,
            "scan_stats": {
                "files_scanned": scan_count,
                "files_skipped": skipped_count,
                "benign_hash_skipped": benign_hash_skipped,
                "patterns_checked": len(_SECURITY_PATTERNS),
                "verification_scope": "static_source_only_exploitability_not_confirmed",
            },
        }
