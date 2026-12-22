"""
RepoBrain V4 — Automated Regression Tests for all V4 stabilization fixes.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.services.ask_repo_pipeline import (
    _ASK_CACHE,
    _is_exact_symbol_location_query,
    _strip_contradictory_line_claims,
    invalidate_ask_cache,
)
from app.services.overview_insights_service import OverviewInsightsService
from app.utils.git_utils import _non_interactive_env, _validate_public_network_host


# ── 1. Ask Repo deterministic fast-path, contradiction guard & cache ─────────

@pytest.mark.parametrize("q,expected", [
    ("Where is BaseCommand.main implemented?", True),
    ("Which file defines APIRoute?", True),
    ("Find the definition of ZodType", True),
    ("What line is Gson defined on?", True),
    ("Explain how Flask handles requests", False),
    ("How does routing work in Gin?", False),
    ("What does this repository do?", False),
])
def test_exact_symbol_location_query_classifier(q: str, expected: bool):
    assert _is_exact_symbol_location_query(q) is expected


def test_strip_contradictory_overload_line_claim():
    sdefs = [
        {"file_path": "src/click/core.py", "start_line": 1010, "end_line": 1121, "is_overload": False, "is_generated_copy": False},
        {"file_path": "src/click/core.py", "start_line": 989, "end_line": 997, "is_overload": True, "is_generated_copy": False},
    ]
    prose = "BaseCommand.main is implemented in `src/click/core.py` on lines 989-997."
    fixed = _strip_contradictory_line_claims(prose, sdefs)
    assert "lines 1010-1121" in fixed
    assert "overload stub at lines 989-997" in fixed


def test_ask_cache_invalidation_is_repo_scoped():
    _ASK_CACHE.clear()
    _ASK_CACHE[("repo-a", "sha1", "v4", "where is x", 8)] = (9999999999.0, {"ok": 1})
    _ASK_CACHE[("repo-b", "sha2", "v4", "where is y", 8)] = (9999999999.0, {"ok": 2})
    invalidate_ask_cache("repo-a")
    assert not any(k[0] == "repo-a" for k in _ASK_CACHE)
    assert any(k[0] == "repo-b" for k in _ASK_CACHE)
    _ASK_CACHE.clear()


# ── 2. Blueprint FlowPath import & architecture guard ────────────────────────

def test_repository_brain_imports_flow_path():
    from app.services import repository_brain_service as rbs
    assert hasattr(rbs, "FlowPath")
    assert hasattr(rbs, "FlowEdgeEvidence")
    assert hasattr(rbs, "FlowBoundary")


def test_repo_classifier_does_not_mark_library_event_driven_from_redis():
    from app.services.repo_classifier import RepoClassifier
    clf = RepoClassifier(MagicMock())
    res = clf._detect_architecture_pattern(
        folder_names={"src", "flask", "tests"},
        all_paths=["src/flask/app.py", "src/flask/signals.py"],
        packages={"redis", "celery", "flask"},
        repo_type="LIBRARY",
    )
    assert res["pattern"] != "Event-Driven Architecture"


# ── 3. Safe static manifest parsing & canonical README priority ──────────────

def test_setup_py_static_parse_never_executes_code(tmp_path: Path):
    sentinel = tmp_path / "pwned.txt"
    evil_setup = f"""
import os
open({str(sentinel)!r}, "w").write("EXECUTED")
from setuptools import setup
EXTRAS = {{"dev": ["pytest>=7.0", "black"]}}
setup(
    name="demo",
    install_requires=["urllib3>=2.0", "certifi"],
    setup_requires=["setuptools>=68"],
    extras_require=EXTRAS,
)
"""
    fake_db = MagicMock()
    fake_db.execute.return_value.all.return_value = [("setup.py", evil_setup)]
    deps = OverviewInsightsService(fake_db)._extract_dependency_breakdown("r1")
    assert not sentinel.exists(), "setup.py MUST NEVER be executed!"
    assert "urllib3" in deps["direct"] and "certifi" in deps["direct"]
    assert "setuptools" in deps["build"]
    assert "pytest" in deps["testing_frameworks"]
    assert "black" in deps["dev"]


def test_setup_cfg_and_gradle_static_parsing():
    cfg = """
[options]
install_requires =
    click>=8.0
    importlib-metadata; python_version < "3.10"
setup_requires =
    wheel

[options.extras_require]
dev =
    pytest>=8.0
    ruff
"""
    gradle = """
dependencies {
    // implementation("com.evil:commented:1.0")
    implementation("com.google.code.gson:gson:2.11.0")
    compileOnly("org.jetbrains:annotations:24.0.0")
    testImplementation("junit:junit:4.13.2")
}
"""
    fake_db = MagicMock()
    fake_db.execute.return_value.all.return_value = [("setup.cfg", cfg), ("build.gradle.kts", gradle)]
    deps = OverviewInsightsService(fake_db)._extract_dependency_breakdown("r2")
    assert "click" in deps["direct"]
    assert "com.google.code.gson:gson" in deps["direct"]
    assert "com.evil:commented" not in deps["direct"]
    assert "wheel" in deps["build"]
    assert "org.jetbrains:annotations" in deps["build"]
    assert "pytest" in deps["testing_frameworks"]
    assert "junit:junit" in deps["testing_frameworks"]
    assert "ruff" in deps["dev"]


def test_readme_prefers_canonical_english_over_translated():
    fake_db = MagicMock()
    fake_db.execute.side_effect = [
        MagicMock(all=lambda: [
            ("README_ZH.md", "这是一个中文说明文档，包含足够的长度来被提取作为摘要。"),
            ("README.md", "TypeScript-first schema validation with static type inference for modern apps."),
        ]),
        MagicMock(all=lambda: []),
        MagicMock(all=lambda: []),
    ]
    summary = OverviewInsightsService(fake_db)._extract_readme_summary("zod-test")
    assert "TypeScript-first schema validation" in summary
    assert "中文" not in summary


def test_readme_falls_back_to_non_english_when_only_readme():
    fake_db = MagicMock()
    fake_db.execute.side_effect = [
        MagicMock(all=lambda: [
            ("README_ZH.md", "这是一个中文说明文档，包含足够的长度来被提取作为唯一仓库摘要。"),
        ]),
        MagicMock(all=lambda: []),
        MagicMock(all=lambda: []),
    ]
    summary = OverviewInsightsService(fake_db)._extract_readme_summary("zh-only")
    assert "中文说明文档" in summary


# ── 4. Security: SSRF, protocol allowlist, /health/runtime ──────────────────

@pytest.mark.parametrize("host", [
    "localhost",
    "127.0.0.1",
    "169.254.169.254",
    "10.0.0.1",
    "192.168.1.5",
    "metadata.google.internal",
])
def test_ssrf_blocks_non_public_hosts(host: str):
    with patch.dict("os.environ", {"REPOBRAIN_ALLOW_PRIVATE_GIT": ""}):
        with pytest.raises(ValueError, match="disallowed"):
            _validate_public_network_host(host)


def test_git_env_restricts_allowed_protocols():
    env = _non_interactive_env()
    assert env["GIT_ALLOW_PROTOCOL"] == "https:http"
    assert env["GIT_TERMINAL_PROMPT"] == "0"


def test_runtime_health_does_not_expose_source_path():
    from app.api.v1.health import runtime_health_check
    res = runtime_health_check()
    assert "source_path" not in res
    assert res.get("module") == "semantic_service.py"
