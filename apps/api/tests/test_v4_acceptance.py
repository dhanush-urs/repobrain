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
    assert env["GIT_CONFIG_KEY_0"] == "http.followRedirects"
    assert env["GIT_CONFIG_VALUE_0"] == "false"


def test_git_clone_enforces_timeout():
    import inspect
    from app.utils import git_utils
    src = inspect.getsource(git_utils.clone_repository)
    assert "kill_after_timeout=" in src


def test_runtime_health_does_not_expose_source_path():
    from app.api.v1.health import runtime_health_check
    res = runtime_health_check()
    assert "source_path" not in res
    assert res.get("module") == "semantic_service.py"


# ── 5. Final release defect fixes ────────────────────────────────────────────

def test_ask_repo_blueprint_evidence_uses_db_model_without_stale_import():
    import inspect
    import json
    from app.services.ask_repo_pipeline import AskRepoPipeline

    src = inspect.getsource(AskRepoPipeline._get_blueprint_evidence)
    assert "_get_cached_blueprint" not in src

    bp_row = MagicMock()
    bp_row.result_json = json.dumps({
        "repository_overview": {"type": "LIBRARY", "type_confidence": 85, "description": "HTTP lib"},
    })
    fake_db = MagicMock()
    fake_db.execute.return_value.scalar_one_or_none.return_value = bp_row
    ev = AskRepoPipeline(fake_db)._get_blueprint_evidence("r-bp")
    assert len(ev) == 1
    assert "LIBRARY" in ev[0].content


def test_ts_abstract_method_override_detection(tmp_path: Path):
    from app.parsers.javascript_parser import JavaScriptParser

    ts_file = tmp_path / "schema.ts"
    ts_file.write_text(
        "abstract class BaseSchema {\n"
        "  abstract validate(x: string): boolean;\n"
        "  parse(x: string): string { return x; }\n"
        "}\n"
        "class StringSchema extends BaseSchema {\n"
        "  override validate(x: string): boolean { return x.length > 0; }\n"
        "}\n",
        encoding="utf-8",
    )
    parsed = JavaScriptParser().parse(ts_file, rel_path="schema.ts")
    qnames = {s["qualified_name"] for s in parsed["symbols"]}
    assert "BaseSchema.validate" in qnames
    assert "StringSchema.validate" in qnames
    inherits = [
        d for d in parsed["dependencies"]
        if d.get("edge_type") == "INHERITS" and d.get("source_symbol") == "StringSchema" and d.get("target_ref") == "BaseSchema"
    ]
    assert len(inherits) >= 1


def test_flow_tracer_resolves_qualified_suffix():
    from app.services.flow_tracer import FlowTracer

    sym = MagicMock(id="sym-handle", qualified_name="lib/application.app.handle", name="handle")
    fake_db = MagicMock()
    fake_db.scalars.side_effect = [
        MagicMock(all=lambda: []),       # exact match
        MagicMock(all=lambda: [sym]),    # suffix match ".app.handle"
    ]
    ids = FlowTracer(fake_db)._resolve_symbol("r-exp", "app.handle")
    assert ids == ["sym-handle"]


def test_repo_classifier_distinguishes_reusable_library_from_monolith():
    from app.services.repo_classifier import RepoClassifier

    clf = RepoClassifier(MagicMock())
    res = clf._detect_architecture_pattern(
        folder_names={"src", "flask", "tests"},
        all_paths=["src/flask/app.py", "examples/wsgi.py"],
        packages={"werkzeug", "jinja2"},
        repo_type="LIBRARY",
    )
    assert res["pattern"] != "Monolith"
    assert res["pattern"] == "Library / Framework Core"

    cli_res = clf._detect_architecture_pattern(
        folder_names={"src", "click", "tests"},
        all_paths=["src/click/core.py"],
        packages=set(),
        repo_type="CLI",
    )
    assert cli_res["pattern"] == "CLI Tool"


def test_blueprint_confidence_report_zero_when_no_evidence():
    from app.services.blueprint_service import BlueprintService
    from app.schemas.repository_brain import RepositoryBrain

    brain = RepositoryBrain(repository_id="r-empty")
    report = BlueprintService(MagicMock())._map_confidence_report(brain)
    assert report.database == 0
    assert report.api == 0
    assert report.domains == 0
    assert report.workflows == 0
    assert report.services == 0
    assert report.tech_stack == 0
    assert report.content_coverage == 0
