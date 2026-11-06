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

        # ── Check 2: Dependency files ────────────────────────────────────────────
        dep_files_found = []
        for dep_file, pm_name in _DEPENDENCY_FILES:
            if any(f.path.endswith(dep_file) for f in files):
                dep_files_found.append({"file": dep_file, "manager": pm_name})
        if dep_files_found:
            checks.append({
                "name": "Dependency manifests present",
                "status": "PASS",
                "evidence": f"{len(dep_files_found)} manifest(s) found: {', '.join(d['file'] for d in dep_files_found)}",
            })

        # ── Check 3: CI/CD config ────────────────────────────────────────────────
        ci_file = None
        for ci_pattern in _CI_PATTERNS:
            if any(ci_pattern in f.path for f in files):
                ci_file = ci_pattern
                break
        if ci_file:
            checks.append({
                "name": "CI/CD configuration present",
                "status": "PASS",
                "evidence": f"Found: {ci_file}",
            })
        else:
            checks.append({
                "name": "CI/CD configuration missing",
                "status": "WARN",
                "evidence": "No CI/CD configuration detected",
            })

        # ── Check 4: Silent exception handlers ───────────────────────────────────
        silent_handlers = []
        for f in files:
            if not f.content:
                continue
            for i, line in enumerate(f.content.splitlines(), 1):
                for pattern, desc in _SILENT_EXCEPT_PATTERNS:
                    if pattern.search(line):
                        silent_handlers.append({
                            "file": f.path,
                            "line": i,
                            "description": desc,
                        })
                        break
        if silent_handlers:
            checks.append({
                "name": "Silent exception handlers detected",
                "status": "WARN",
                "evidence": f"{len(silent_handlers)} silent handler(s) found",
            })

        # ── Check 5: Config file validity ────────────────────────────────────────
        invalid_configs = []
        import yaml
        import tomllib
        for f in files:
            if not f.content:
                continue
            bn = f.path.rsplit("/", 1)[-1]
            if bn.endswith(".json"):
                try:
                    json.loads(f.content)
                except Exception as e:
                    invalid_configs.append({"file": f.path, "error": str(e)})
            elif bn.endswith((".yaml", ".yml")):
                try:
                    yaml.safe_load(f.content)
                except Exception as e:
                    invalid_configs.append({"file": f.path, "error": str(e)})
            elif bn.endswith(".toml"):
                try:
                    tomllib.loads(f.content)
                except Exception as e:
                    invalid_configs.append({"file": f.path, "error": str(e)})
        if invalid_configs:
            checks.append({
                "name": "Invalid configuration files",
                "status": "FAIL",
                "evidence": f"{len(invalid_configs)} invalid config file(s)",
            })

        # ── Check 6: Docker ──────────────────────────────────────────────────────
        docker_files = [f for f in files if any(p in f.path for p in _DOCKER_PATTERNS)]
        if docker_files:
            checks.append({
                "name": "Docker configuration present",
                "status": "PASS",
                "evidence": f"{len(docker_files)} Docker file(s) found",
            })

        # ── Deterministic Findings (Grounded Evidence) ────────────────────────
        deterministic_findings: list[Finding] = []
        for sh in silent_handlers[:4]:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Silent exception swallowed in `{sh['file'].rsplit('/', 1)[-1]}`",
                severity="high",
                evidence=[Evidence(
                    file=sh["file"],
                    start_line=sh["line"],
                    end_line=sh["line"],
                    source_excerpt=sh["description"],
                    reason=f"Silent exception handler at line {sh['line']}.",
                )],
                impact="Exceptions are caught and ignored, masking critical failures and making debugging difficult.",
                recommendation="Add error logging or re-raise the exception after handling.",
                tags=["reliability", "error-handling", "silent-failure"],
            ))

        for ic in invalid_configs[:3]:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding=f"Invalid configuration file: `{ic['file'].rsplit('/', 1)[-1]}`",
                severity="high",
                evidence=[Evidence(
                    file=ic["file"],
                    start_line=1,
                    end_line=1,
                    source_excerpt=ic["error"][:150],
                    reason="Config file failed validation/parsing.",
                )],
                impact="Malformed configuration can crash application boot or lead to undefined runtime behavior.",
                recommendation=f"Fix syntax error in configuration file: {ic['error']}",
                tags=["reliability", "configuration"],
            ))

        if not test_files and non_test_code:
            first_code_file = non_test_code[0].path if non_test_code else (files[0].path if files else "")
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="Missing automated test suite",
                severity="high",
                evidence=[Evidence(
                    file=first_code_file,
                    start_line=1,
                    end_line=1,
                    reason=f"0 test files found for {len(non_test_code)} source code files.",
                )],
                impact="Code regressions and edge-case bugs cannot be automatically detected.",
                recommendation="Implement automated tests using pytest, jest, or standard testing frameworks.",
                tags=["reliability", "testing"],
            ))

        if not ci_file and len(non_test_code) >= 5:
            first_code_file = non_test_code[0].path if non_test_code else (files[0].path if files else "")
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="Missing CI/CD pipeline",
                severity="medium",
                evidence=[Evidence(
                    file=first_code_file,
                    start_line=1,
                    end_line=1,
                    reason="No GitHub Actions, GitLab CI, or CI configuration files found in repository root.",
                )],
                impact="Pull requests and commits are not automatically tested before merging.",
                recommendation="Configure GitHub Actions or CI/CD workflow to run automated linting and tests.",
                tags=["reliability", "ci-cd"],
            ))

        if not deterministic_findings and files:
            deterministic_findings.append(Finding(
                agent=self.AGENT_NAME,
                finding="Repository health verified",
                severity="low",
                evidence=[Evidence(
                    file=files[0].path,
                    start_line=1,
                    end_line=1,
                    reason=f"Basic repository structure verified across {len(files)} files.",
                )],
                impact="No critical reliability anti-patterns detected in static analysis.",
                recommendation="Maintain test coverage and continuous integration checks.",
                tags=["reliability", "health"],
            ))

        # ── Findings (LLM Synthesis with Deterministic Fallback) ──────────────
        from app.agents.v2.llm_helper import ask_llm_for_findings
        
        data_context = "Reliability Context:\n"
        data_context += f"Test Files: {len(test_files)}\n"
        data_context += f"Source Files: {len(non_test_code)}\n"
        data_context += f"Dependency Files Found: {dep_files_found}\n"
        data_context += f"CI/CD Config Found: {ci_file}\n"
        data_context += f"Silent Exceptions (Sample):\n"
        for sh in silent_handlers[:20]:
             data_context += f"  {sh['file']}:{sh['line']} - {sh['description']}\n"
             
        data_context += "Invalid Config Files:\n"
        for ic in invalid_configs:
             data_context += f"  {ic['file']}: {ic['error']}\n"
             
        system_prompt = (
            "You are an expert site reliability engineer analyzing a codebase's health metrics. "
            "Identify severe issues like missing tests for core components, lack of CI/CD, "
            "swallowed exceptions, and broken configuration files. "
            "Do not complain about missing tests if it's a small script or configuration repository, use judgement. "
            "Base your findings STRICTLY on the provided data context."
        )
        
        findings = ask_llm_for_findings(
            self.AGENT_NAME, system_prompt, data_context, repo_id, fallback_findings=deterministic_findings
        )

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
