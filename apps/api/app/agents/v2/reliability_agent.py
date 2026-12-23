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

import ast
import json
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.v2.evidence import Evidence, Finding, count_by_severity
from app.db.models.file import File
from app.db.models.repository import Repository
from app.parsers.file_classifier import classify_source_role

logger = logging.getLogger(__name__)

_NON_PY_EMPTY_CATCH_PATTERNS = [
    (re.compile(r"\bcatch\s*\(\s*\)\s*\{\s*\}"), "Empty catch block `catch() {}`"),
    (re.compile(r"\bcatch\s*\([^)]+\)\s*\{\s*\}"), "Empty catch block `catch(e) {}`"),
    (re.compile(r"\.catch\s*\(\s*\([^)]*\)\s*=>\s*\{\s*\}\s*\)"), "Empty `.catch()` handler"),
]


def _detect_python_silent_excepts(content: str, file_path: str) -> list[dict]:
    """Use Python AST to distinguish silent exception handlers from logged/re-raised ones."""
    results: list[dict] = []
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return results

    lines = content.splitlines()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        body = node.body or []
        ln = getattr(node, "lineno", 1)
        snippet = lines[ln - 1].strip()[:120] if 1 <= ln <= len(lines) else "except:"
        is_bare = node.type is None

        # Determine if body is strictly silent (pass / Ellipsis / continue / bare return None)
        is_silent = True
        for stmt in body:
            if isinstance(stmt, ast.Pass):
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis:
                continue
            if isinstance(stmt, ast.Continue):
                continue
            if isinstance(stmt, ast.Return) and (stmt.value is None or (isinstance(stmt.value, ast.Constant) and stmt.value.value is None)):
                continue
            is_silent = False
            break

        if is_silent:
            results.append({
                "file": file_path,
                "line": ln,
                "description": (
                    f"Bare silent `except:` ({snippet})"
                    if is_bare
                    else f"Silent exception handler ({snippet})"
                ),
                "severity": "high" if is_bare else "medium",
            })
    return results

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

        # ── Check 1: Test files discovered (NOT test execution / coverage) ──────
        test_files = [f for f in files if classify_source_role(f.path) == "test"]
        non_test_code = [
            f for f in files
            if classify_source_role(f.path) == "production"
            and f.language in ("Python", "JavaScript", "TypeScript", "Java", "Go", "Ruby", "Rust", "C#", "PHP")
        ]

        if test_files:
            checks.append({
                "name": "Test files discovered",
                "status": "INFO",
                "evidence": f"{len(test_files)} test file(s) discovered (execution: NOT RUN; coverage: NOT MEASURED)",
                "example": test_files[0].path if test_files else None,
            })
        else:
            checks.append({
                "name": "Test files discovered",
                "status": "WARN",
                "evidence": "0 test files discovered (execution: NOT RUN; coverage: NOT MEASURED)",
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

        # ── Check 4: Silent exception handlers (production code only, AST for Python) ──
        silent_handlers = []
        for f in files:
            if not f.content:
                continue
            if classify_source_role(f.path) != "production":
                continue
            if f.extension == ".py":
                silent_handlers.extend(_detect_python_silent_excepts(f.content, f.path))
            elif f.extension in {".js", ".ts", ".jsx", ".tsx", ".java", ".go", ".cs", ".php"}:
                for i, line in enumerate(f.content.splitlines(), 1):
                    s = line.lstrip()
                    if s.startswith(("//", "/*", "*")):
                        continue
                    for pattern, desc in _NON_PY_EMPTY_CATCH_PATTERNS:
                        if pattern.search(line):
                            silent_handlers.append({
                                "file": f.path,
                                "line": i,
                                "description": desc,
                                "severity": "medium",
                            })
                            break
        if silent_handlers:
            checks.append({
                "name": "Silent exception handlers detected",
                "status": "WARN",
                "evidence": f"{len(silent_handlers)} silent handler(s) found in production code",
            })

        # ── Check 5: Config file validity (only actual config/build manifests) ───
        invalid_configs = []
        import yaml
        import tomllib
        for f in files:
            if not f.content:
                continue
            if classify_source_role(f.path) not in ("config", "build"):
                continue
            bn = f.path.rsplit("/", 1)[-1]
            if bn.endswith(".json") and "tsconfig" not in bn:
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
                severity=sh.get("severity", "medium"),
                evidence=[Evidence(
                    file=sh["file"],
                    start_line=sh["line"],
                    end_line=sh["line"],
                    source_excerpt=sh["description"],
                    reason=f"AST/static detection of silent exception handler in production source at line {sh['line']}.",
                )],
                impact="Exceptions caught silently can mask failures and hinder debugging.",
                recommendation="Log the exception with context or re-raise after cleanup.",
                tags=["reliability", "error-handling", "silent-failure", "static-verified"],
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

        # ── Runtime checks (explicitly NOT_RUN / NOT_MEASURED) ────────────────
        for check_name in ["Build", "Tests (execution)", "Lint", "Type check", "API smoke test"]:
            checks.append({
                "name": check_name,
                "status": "NOT_RUN",
                "evidence": "Not executed in static analysis mode (SANDBOX_UNAVAILABLE)",
            })
        checks.append({
            "name": "Code coverage",
            "status": "NOT_MEASURED",
            "evidence": "Coverage is not measured without running the test suite in an isolated sandbox",
        })

        # ── Overall assessment (never report HEALTHY when runtime checks are NOT_RUN) ──
        fail_count = sum(1 for c in checks if c["status"] == "FAIL")
        warn_count = sum(1 for c in checks if c["status"] == "WARN")
        pass_count = sum(1 for c in checks if c["status"] == "PASS")

        if fail_count >= 3:
            overall = "BROKEN"
        elif fail_count >= 1 or warn_count >= 3:
            overall = "DEGRADED"
        else:
            overall = "STATIC_ONLY_OK"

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
                "not_run": sum(1 for c in checks if c["status"] == "NOT_RUN"),
                "not_measured": sum(1 for c in checks if c["status"] == "NOT_MEASURED"),
                "sandbox_unavailable": sum(1 for c in checks if c["status"] == "NOT_RUN"),
                "tests_discovered": len(test_files),
                "test_files": len(test_files),
                "tests_executed": "NOT_RUN",
                "coverage": "NOT_MEASURED",
                "silent_exception_count": len(silent_handlers),
            },
        }
