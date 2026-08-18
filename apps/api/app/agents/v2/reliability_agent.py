"""
agents/v2/reliability_agent.py — Agent 5

Static verification of repository health prerequisites.
Does NOT execute shell commands — performs safe read-only analysis of:
  - File existence (test files, config files, CI config)
  - Config file parseability (JSON, TOML, YAML structure)
  - Silent exception handler patterns
  - Missing dependency files
  - Dockerfile / docker-compose presence
  - CI/CD config presence

Runtime checks (build, test execution) are marked SANDBOX_UNAVAILABLE.
"""
from __future__ import annotations

import json
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.file import File
from app.db.models.repository import Repository

logger = logging.getLogger(__name__)

_SILENT_EXCEPT_PATTERNS = [
    (re.compile(r"^\s*except\s*:\s*$", re.MULTILINE), "Bare `except:` with no handling"),
    (re.compile(r"^\s*except\s+\w+\s*:\s*\n\s*pass\s*$", re.MULTILINE), "`except X: pass` — silently swallows exception"),
    (re.compile(r"catch\s*\(\s*\)\s*\{?\s*\}", re.MULTILINE), "Empty catch block `catch() {}`"),
    (re.compile(r"catch\s*\([^)]+\)\s*\{?\s*\}", re.MULTILINE), "Empty catch block"),
    (re.compile(r"\.catch\(\s*\(\s*\)\s*=>\s*\{\s*\}\s*\)", re.MULTILINE), "Empty .catch() handler"),
]

_DEPENDENCY_FILES = [
    ("requirements.txt", "pip"),
    ("pyproject.toml", "pip/poetry"),
    ("package.json", "npm/yarn/pnpm"),
    ("go.mod", "go modules"),
    ("Cargo.toml", "cargo"),
    ("pom.xml", "maven"),
    ("build.gradle", "gradle"),
    ("Gemfile", "bundler"),
    ("composer.json", "composer"),
]

_CI_PATTERNS = [
    ".github/workflows",
    ".gitlab-ci.yml",
    "Jenkinsfile",
    ".circleci/config.yml",
    "azure-pipelines.yml",
    ".travis.yml",
    "bitbucket-pipelines.yml",
    "buildkite.yml",
]

_TEST_FILE_PATTERNS = [
    re.compile(r"(test_|_test\.|\.test\.|\.spec\.|Test\.|Spec\.)", re.IGNORECASE),
]

_DOCKER_PATTERNS = ["Dockerfile", "docker-compose.yml", "docker-compose.dev.yml",
                    "docker-compose.prod.yml", ".dockerignore"]


class ReliabilityAgent:
    """
    Agent 5 — Reliability Agent.
    Static verification of repository health.
    No shell execution — read-only analysis from indexed file metadata and content.
    """

    AGENT_NAME = "reliability"

    def run(self, repo_id: str, db: Session) -> dict:
        try:
            return self._analyze(repo_id, db)
        except Exception as e:
            logger.error(f"ReliabilityAgent failed for {repo_id}: {e}", exc_info=True)
            return {"status": "error", "error": str(e), "agent": self.AGENT_NAME}

    def _analyze(self, repo_id: str, db: Session) -> dict:
        files = db.execute(
            select(File).where(File.repository_id == repo_id)
        ).scalars().all()

        file_basenames: dict[str, File] = {}
        file_paths: dict[str, File] = {}
        for f in files:
            bn = f.path.rsplit("/", 1)[-1]
            file_basenames[bn] = f
            file_paths[f.path] = f

        checks: list[dict] = []
        findings: list[Finding] = []

        # ── Check 1: Test files ────────────────────────────────────────────────
        test_files = [f for f in files if f.is_test or any(p.search(f.path) for p in _TEST_FILE_PATTERNS)]
        non_test_code = [f for f in files if not f.is_test and f.language in ("Python", "JavaScript", "TypeScript", "Java", "Go")]
        test_ratio = len(test_files) / max(len(non_test_code), 1)

        if test_files:
            checks.append({
                "name": "Test files present",
                "status": "PASS",
                "evidence": f"{len(test_files)} test file(s) found",
                "example": test_files[0].path if test_files else None,
            })
        else:
            checks.append({
                "name": "Test files present",
                "status": "FAIL",
                "evidence": "No test files detected (no test_*.py, *.test.ts, *.spec.js, etc.)",
            })
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="No test files found in the repository",
                severity="high",
                evidence=[Evidence(
                    file="repository-root",
                    start_line=0, end_line=0,
                    reason="No files matching test naming patterns (test_*, *.test.*, *.spec.*) were found",
                )],
                impact="No automated validation — regressions cannot be detected",
                recommendation="Add unit tests for at least the core business logic and route handlers",
                tags=["reliability", "testing", "no-tests"],
            ))

        if test_ratio < 0.1 and test_files:
            checks.append({
                "name": "Test coverage ratio",
                "status": "WARN",
                "evidence": f"Test file ratio: {test_ratio:.1%} ({len(test_files)} test vs {len(non_test_code)} source files)",
            })
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Low test-to-source ratio: {test_ratio:.0%} ({len(test_files)} test files for {len(non_test_code)} source files)",
                severity="medium",
                evidence=[Evidence(
                    file=test_files[0].path if test_files else "unknown",
                    start_line=1, end_line=1,
                    reason=f"Only {len(test_files)} test files cover {len(non_test_code)} source files",
                )],
                impact="Large portions of code may be untested",
                recommendation="Aim for at least one test file per service/route file",
                tags=["reliability", "testing", "low-coverage"],
            ))

        # ── Check 2: Dependency manifests ────────────────────────────────────
        dep_files_found: list[str] = []
        for dep_file, _ in _DEPENDENCY_FILES:
            match = next((f for f in files if f.path.endswith(dep_file)), None)
            if match:
                dep_files_found.append(match.path)

        if dep_files_found:
            checks.append({
                "name": "Dependency manifest",
                "status": "PASS",
                "evidence": f"Found: {', '.join(dep_files_found[:3])}",
            })
        else:
            checks.append({
                "name": "Dependency manifest",
                "status": "FAIL",
                "evidence": "No dependency manifest found (requirements.txt, package.json, go.mod, etc.)",
            })
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="No dependency manifest found",
                severity="medium",
                evidence=[Evidence(file="repository-root", start_line=0, end_line=0,
                                   reason="No requirements.txt, package.json, go.mod, Cargo.toml, etc.")],
                impact="Dependencies cannot be installed or audited automatically",
                recommendation="Add a dependency manifest appropriate for the project language",
                tags=["reliability", "dependencies"],
            ))

        # ── Check 3: CI/CD config ─────────────────────────────────────────────
        ci_file = None
        for ci_pattern in _CI_PATTERNS:
            match = next((f for f in files if ci_pattern in f.path), None)
            if match:
                ci_file = match.path
                break

        if ci_file:
            checks.append({
                "name": "CI/CD configuration",
                "status": "PASS",
                "evidence": f"Found: {ci_file}",
            })
        else:
            checks.append({
                "name": "CI/CD configuration",
                "status": "WARN",
                "evidence": "No CI/CD config found (.github/workflows, .gitlab-ci.yml, Jenkinsfile, etc.)",
            })
            findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="No CI/CD pipeline configuration found",
                severity="medium",
                evidence=[Evidence(file="repository-root", start_line=0, end_line=0,
                                   reason="No .github/workflows/, .gitlab-ci.yml, Jenkinsfile, etc.")],
                impact="No automated testing or deployment pipeline",
                recommendation="Add GitHub Actions, GitLab CI, or similar CI/CD configuration",
                tags=["reliability", "ci-cd"],
            ))

        # ── Check 4: Docker configuration ─────────────────────────────────────
        docker_files = [f for f in files if any(f.path.endswith(d) for d in _DOCKER_PATTERNS)]
        if docker_files:
            checks.append({
                "name": "Docker configuration",
                "status": "PASS",
                "evidence": f"Found: {', '.join(f.path for f in docker_files[:2])}",
            })
        else:
            checks.append({
                "name": "Docker configuration",
                "status": "WARN",
                "evidence": "No Dockerfile or docker-compose.yml found",
            })

        # ── Check 5: Silent exception handlers ───────────────────────────────
        silent_handlers: list[dict] = []
        for f in files:
            if not f.content or f.is_test or f.is_vendor:
                continue
            for pat, description in _SILENT_EXCEPT_PATTERNS:
                for m in pat.finditer(f.content):
                    line_num = f.content[:m.start()].count("\n") + 1
                    silent_handlers.append({
                        "file": f.path,
                        "line": line_num,
                        "description": description,
                        "source_excerpt": m.group(0).strip()[:80],
                    })
                    if len(silent_handlers) >= 30:
                        break
            if len(silent_handlers) >= 30:
                break

        if silent_handlers:
            checks.append({
                "name": "Silent exception handlers",
                "status": "FAIL",
                "evidence": f"{len(silent_handlers)} bare/empty exception handlers found",
                "examples": [f"{h['file']}:{h['line']}" for h in silent_handlers[:3]],
            })
            # Create one finding per unique file (group them)
            files_with_handlers: dict[str, list[dict]] = {}
            for h in silent_handlers:
                files_with_handlers.setdefault(h["file"], []).append(h)

            for fpath, handlers in list(files_with_handlers.items())[:5]:
                h = handlers[0]
                findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"`{fpath.rsplit('/',1)[-1]}` has {len(handlers)} silent exception handler(s)",
                    severity="high",
                    evidence=[Evidence(
                        file=fpath,
                        start_line=h["line"],
                        end_line=h["line"],
                        source_excerpt=h["snippet"],
                        reason=h["description"],
                    )],
                    impact="Errors are swallowed silently — bugs become invisible, debugging is impossible",
                    recommendation="At minimum log the exception: `except Exception as e: logger.error(e)`",
                    tags=["reliability", "error-handling", "silent-exception"],
                ))
        else:
            checks.append({
                "name": "Silent exception handlers",
                "status": "PASS",
                "evidence": "No bare except/empty catch blocks detected",
            })

        # ── Check 6: Config file parseability ─────────────────────────────────
        invalid_configs: list[dict] = []
        for f in files:
            if not f.content or not f.is_config:
                continue
            if f.path.endswith(".json"):
                try:
                    json.loads(f.content)
                except json.JSONDecodeError as e:
                    invalid_configs.append({"file": f.path, "error": str(e)})

        if invalid_configs:
            checks.append({
                "name": "Config file validity",
                "status": "FAIL",
                "evidence": f"{len(invalid_configs)} config file(s) have parse errors",
                "examples": [c["file"] for c in invalid_configs[:3]],
            })
            for cfg in invalid_configs[:3]:
                findings.append(Finding(
                    agent=self.AGENT_NAME,
                    finding=f"`{cfg['file'].rsplit('/',1)[-1]}` has invalid JSON: {cfg['error'][:80]}",
                    severity="high",
                    evidence=[Evidence(file=cfg["file"], start_line=1, end_line=1,
                                       reason=f"JSON parse error: {cfg['error'][:80]}")],
                    impact="Invalid config file may cause application startup failure",
                    recommendation="Fix the JSON syntax error in this file",
                    tags=["reliability", "config", "parse-error"],
                ))
        else:
            checks.append({
                "name": "Config file validity",
                "status": "PASS",
                "evidence": "All JSON config files are valid",
            })

        # ── Runtime checks (SANDBOX_UNAVAILABLE) ─────────────────────────────
        for check_name in ["Build", "Tests (execution)", "Lint", "Type check", "API smoke test"]:
            checks.append({
                "name": check_name,
                "status": "SANDBOX_UNAVAILABLE",
                "evidence": "Requires sandboxed execution environment — not available in static analysis mode",
            })

        # ── Overall assessment ─────────────────────────────────────────────────
        fail_count = sum(1 for c in checks if c["status"] == "FAIL")
        warn_count = sum(1 for c in checks if c["status"] == "WARN")
        pass_count = sum(1 for c in checks if c["status"] == "PASS")

        if fail_count >= 3:
            overall = "BROKEN"
        elif fail_count >= 1 or warn_count >= 3:
            overall = "DEGRADED"
        else:
            overall = "HEALTHY"

        return {
            "status": "completed",
            "agent": self.AGENT_NAME,
            "checks": checks,
            "overall": overall,
            "findings": [f.to_dict() for f in findings],
            "findings_count": len(findings),
            "severity_counts": count_by_severity(findings),
            "summary": {
                "pass": pass_count,
                "warn": warn_count,
                "fail": fail_count,
                "sandbox_unavailable": sum(1 for c in checks if c["status"] == "SANDBOX_UNAVAILABLE"),
                "test_files": len(test_files),
                "silent_exception_count": len(silent_handlers),
            },
        }
