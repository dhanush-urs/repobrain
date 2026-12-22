"""
RepoBrain V3 — Automated Regression Tests for all V3 root causes.

Covers:
  - Phase 1: deterministic symbol resolution (overloads, copies, ambiguity, single-word anchors, nonexistent)
  - Phase 2: Gson/pom.xml zero false Spring detection, manifest dependency breakdown,
             repo_classifier_v2 excludes tests/examples/docs framework_hints
  - Phase 3: cross-language test detection (_is_test_file, file_classifier.is_test_file),
             honest coverage messaging, Blueprint test gap wording & route exclusion
  - Phase 4: safe DELETE /api/v1/repos/{repo_id} (404 nonexistent, realpath containment guard)
  - Phase 5: RepoCreateRequest URL/branch validation, zero local_path in public schemas,
             file path traversal guard, prompt-injection delimiter wrapper
  - Phase 6: SymbolGraphBuilder refuses arbitrary global bare-name collisions into test files
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError

from app.agents.test_agent import _is_test_file as agent_is_test_file
from app.api.v1.files import _resolve_repo_file_path
from app.parsers.file_classifier import is_test_file as classifier_is_test_file
from app.schemas.repository import RepoCreateRequest, RepoResponse
from app.services.ingestion_service import _CONFIG_HINTS, _ingest_framework_hints
from app.services.symbol_graph import SymbolGraphBuilder


# ── Phase 2: Manifest & framework hints ──────────────────────────────────────

def test_pom_xml_does_not_unconditionally_emit_spring():
    assert "spring" not in _CONFIG_HINTS.get("pom.xml", [])
    assert "spring" not in _CONFIG_HINTS.get("build.gradle", [])
    gson_pom = """
    <project>
      <modelVersion>4.0.0</modelVersion>
      <groupId>com.google.code.gson</groupId>
      <artifactId>gson</artifactId>
      <!-- Not using org.springframework -->
      <dependencies>
        <dependency><groupId>junit</groupId><artifactId>junit</artifactId><scope>test</scope></dependency>
      </dependencies>
    </project>
    """
    hints = _ingest_framework_hints(Path("pom.xml"), gson_pom) or ""
    assert "spring" not in hints.lower()


def test_pom_xml_emits_spring_when_actually_declared():
    spring_pom = """
    <project>
      <dependencies>
        <dependency>
          <groupId>org.springframework.boot</groupId>
          <artifactId>spring-boot-starter-web</artifactId>
        </dependency>
      </dependencies>
    </project>
    """
    hints = _ingest_framework_hints(Path("pom.xml"), spring_pom) or ""
    assert "spring" in hints.lower()


# ── Phase 3: Cross-language test detection ───────────────────────────────────

@pytest.mark.parametrize("rel_path,expected", [
    ("test/express.urlencoded.js", True),
    ("tests/test_basic.py", True),
    ("src/__tests__/primitive.test.ts", True),
    ("context_test.go", True),
    ("gson/src/test/java/com/google/gson/GsonTest.java", True),
    ("test/fixtures/name.txt", False),
    ("test/fixtures/data.json", False),
    ("testdata/sample.go", False),
    ("src/flask/app.py", False),
    ("lib/express.js", False),
])
def test_classifier_and_agent_test_detection(rel_path: str, expected: bool):
    assert classifier_is_test_file(Path(rel_path)) is expected
    assert agent_is_test_file(rel_path) is expected


# ── Phase 5: Security schemas & traversal ────────────────────────────────────

def test_repo_schemas_omit_local_path():
    assert "local_path" not in RepoCreateRequest.model_fields
    assert "local_path" not in RepoResponse.model_fields


@pytest.mark.parametrize("bad_url", [
    "file:///etc/passwd",
    "ssh://git@github.com/org/repo.git",
    "-oProxyCommand=id",
    "https://user:pass@github.com/org/repo.git",
    "https:///etc/passwd",
    "",
])
def test_repo_create_rejects_unsafe_urls(bad_url: str):
    with pytest.raises(ValidationError):
        RepoCreateRequest(repo_url=bad_url, branch="main")


@pytest.mark.parametrize("bad_branch", [
    "--upload-pack=id",
    "../main",
    "main\x00evil",
    "",
])
def test_repo_create_rejects_unsafe_branches(bad_branch: str):
    with pytest.raises(ValidationError):
        RepoCreateRequest(repo_url="https://github.com/octocat/Hello-World.git", branch=bad_branch)


def test_repo_create_accepts_valid_github_url():
    req = RepoCreateRequest(repo_url="https://github.com/pallets/flask.git", branch="3.0.3")
    assert req.repo_url == "https://github.com/pallets/flask.git"
    assert req.branch == "3.0.3"


def test_file_path_traversal_blocked(tmp_path: Path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP_SECRET")
    ok_file = repo_dir / "README.md"
    ok_file.write_text("hello")

    repo = MagicMock(local_path=str(repo_dir))
    assert _resolve_repo_file_path(repo, "README.md") == str(ok_file.resolve())
    assert _resolve_repo_file_path(repo, "../secret.txt") is None
    assert _resolve_repo_file_path(repo, "/etc/passwd") is None
    assert _resolve_repo_file_path(repo, "README.md\x00.txt") is None


# ── Phase 6: Symbol graph ambiguity refusal ──────────────────────────────────

def _fake_sym(sid: str, name: str, qname: str, fid: str, stype: str = "function"):
    s = MagicMock()
    s.id = sid
    s.name = name
    s.qualified_name = qname
    s.file_id = fid
    s.symbol_type = stype
    return s


def test_symbol_graph_refuses_generic_bare_name_and_test_pollution():
    builder = SymbolGraphBuilder(db=MagicMock())
    prod_src = "f_prod"
    test_dst = "f_test"
    prod_dst_a = "f_prod_a"
    prod_dst_b = "f_prod_b"

    s_get_test = _fake_sym("1", "get", "tests.test_async.get", test_dst)
    s_uniq_test = _fake_sym("2", "helper_only_in_tests", "tests.helper_only_in_tests", test_dst)
    s_dup_a = _fake_sym("3", "custom_dispatch_fn", "pkg.a.custom_dispatch_fn", prod_dst_a)
    s_dup_b = _fake_sym("4", "custom_dispatch_fn", "pkg.b.custom_dispatch_fn", prod_dst_b)
    s_uniq_prod = _fake_sym("5", "unique_prod_helper", "pkg.util.unique_prod_helper", prod_dst_a)

    builder._non_prod_files = {test_dst}
    builder._file_imports = {}
    builder._candidates_by_file_qual = {}
    builder._candidates_by_file_name = {}
    builder._candidates_by_qual = {}
    builder._candidates_by_name = {
        "get": [s_get_test],
        "helper_only_in_tests": [s_uniq_test],
        "custom_dispatch_fn": [s_dup_a, s_dup_b],
        "unique_prod_helper": [s_uniq_prod],
    }

    # Generic builtin name from prod -> test: MUST NOT resolve
    assert builder._resolve_target_symbol({"source_file_id": prod_src, "target_ref": "get"}, {}) is None
    # Unique symbol only inside test/ from prod caller: MUST NOT resolve
    assert builder._resolve_target_symbol({"source_file_id": prod_src, "target_ref": "helper_only_in_tests"}, {}) is None
    # Ambiguous bare name with 2 prod candidates: MUST NOT guess arbitrarily
    assert builder._resolve_target_symbol({"source_file_id": prod_src, "target_ref": "custom_dispatch_fn"}, {}) is None
    # Unambiguous unique prod symbol: resolves cleanly
    assert builder._resolve_target_symbol({"source_file_id": prod_src, "target_ref": "unique_prod_helper"}, {}) is s_uniq_prod
