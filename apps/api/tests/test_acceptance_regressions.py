"""
Regression tests for systemic root causes discovered during acceptance validation.
Uses only generic synthetic fixtures — no hardcoded upstream repository names or counts.
"""
from pathlib import Path
from unittest.mock import patch

import pytest
from git import GitCommandError

from app.parsers.framework_detector import detect_frameworks
from app.parsers.javascript_parser import JavaScriptTreeSitterParser
from app.parsers.python_parser import PythonParser
from app.services.graph_builder_v2 import get_edge_types_for_filter
from app.utils.file_utils import count_lines
from app.utils.git_utils import clone_repository


def test_count_lines_trailing_newline():
    assert count_lines("") == 0
    assert count_lines("a\nb\nc") == 3
    assert count_lines("a\nb\nc\n") == 3


def test_clone_repository_missing_ref_raises(tmp_path: Path):
    target = tmp_path / "repo"
    with patch("app.utils.git_utils.build_repo_local_path", return_value=target), \
         patch("app.utils.git_utils.Repo.clone_from") as mock_clone:
        mock_clone.side_effect = GitCommandError(
            "git clone", 128, stderr="fatal: Remote branch nonexistent-ref not found in upstream origin"
        )
        with pytest.raises(ValueError, match="nonexistent-ref"):
            clone_repository("https://github.com/example/demo.git", "demo-id", branch="nonexistent-ref")
        # Must NOT silently fall back to cloning default branch
        assert mock_clone.call_count == 1


def test_framework_detector_js_with_makefile_not_kernel(tmp_path: Path):
    (tmp_path / "package.json").write_text('{"name": "express", "dependencies": {}}')
    (tmp_path / "Makefile").write_text("test:\n\tnpm test\n")
    (tmp_path / "index.js").write_text("module.exports = {};\n")
    fws, state = detect_frameworks(tmp_path)
    assert "Kernel / System Software" not in fws
    assert state.get("candidate") == "Web Framework"
    assert "Express" in fws


def test_framework_detector_pep621_pyproject_with_dockerfile(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "fastapi"\ndependencies = ["pydantic>=2.0", "starlette>=0.38"]\n'
    )
    (tmp_path / "Dockerfile").write_text("FROM python:3.12\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    fws, state = detect_frameworks(tmp_path)
    assert "Distributed System" not in fws
    assert state.get("candidate") == "Web Framework"
    assert "FastAPI" in fws


def test_js_parser_commonjs_assignment_and_require(tmp_path: Path):
    js_file = tmp_path / "sample.js"
    js_file.write_text(
        "var helper = require('./helper');\n"
        "var svc = {};\n"
        "svc.handle = function handle(req, res) { return helper(req); };\n"
        "svc.use = function use(fn) { return fn; };\n"
    )
    res = JavaScriptTreeSitterParser().parse(js_file, rel_path="lib/sample.js")
    qnames = {s["qualified_name"] for s in res["symbols"]}
    assert "svc.handle" in qnames
    assert "svc.use" in qnames
    imports = [d for d in res["dependencies"] if d["edge_type"] == "AST_IMPORT"]
    assert any(d["target_ref"] == "./helper" for d in imports)


def test_python_parser_self_method_call_verified(tmp_path: Path):
    py_file = tmp_path / "widget.py"
    py_file.write_text(
        "class Widget:\n"
        "    def inner(self):\n"
        "        return 1\n"
        "    def outer(self):\n"
        "        return self.inner()\n"
    )
    res = PythonParser().parse(py_file, rel_path="widget.py")
    qnames = {s["qualified_name"] for s in res["symbols"]}
    assert "Widget.inner" in qnames
    assert "Widget.outer" in qnames
    calls = [d for d in res["dependencies"] if d["edge_type"] == "CALLS" and d["target_ref"] == "inner"]
    assert any(c["status"] == "STATIC_VERIFIED" and c["target_qualified"] == "Widget.inner" for c in calls)


def test_graph_filter_includes_uppercase_ast_types():
    assert "AST_IMPORT" in get_edge_types_for_filter("imports")
    assert "CALLS" in get_edge_types_for_filter("flow")
    assert "HANDLES" in get_edge_types_for_filter("api")


def test_rag_service_import_fixed():
    from app.services.claim_verifier import ClaimVerifier
    from app.services.guided_demo_service import GuidedDemoService
    assert ClaimVerifier is not None
    assert GuidedDemoService is not None

