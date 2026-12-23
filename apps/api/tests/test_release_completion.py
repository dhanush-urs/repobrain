"""
Regression tests for RepoBrain Final Release Completion:
  - Task 1: Safe automatic Git default branch detection & RepoCreateRequest validation
  - Task 2: Bounded retries, terminal failure fast-fail, deleted-repo StaleDataError guards
  - Task 4: Agent false-positive fixes (synthetic cycle edges, generated JSON DB scan, write-in-loop severity, end_line clamping)
  - Task 6: Adversarial claim_validator.py typed evidence gates (all 10 cases)
"""
from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from app.schemas.repository import RepoCreateRequest
from app.schemas.repository_brain import EvidencePack, EvidenceRef, EvidenceSourceType, EvidenceStatus
from app.services.claim_validator import DeterministicClaimValidator
from app.services.evidence_gate import Evidence
from app.services.evidence_pack_service import EvidencePackContext
from app.services.indexing_healer import MAX_RETRIES, _TERMINAL, IndexingHealer, classify_failure
from app.utils.git_utils import _classify_clone_error, resolve_default_branch


# ── Task 1: Git default branch auto-detection ────────────────────────────────

def test_repo_create_request_optional_branch():
    from pydantic import ValidationError

    r1 = RepoCreateRequest(repo_url="https://github.com/pallets/flask.git")
    assert r1.branch is None
    r3 = RepoCreateRequest(repo_url="https://github.com/pallets/flask.git", branch="develop")
    assert r3.branch == "develop"
    with pytest.raises(ValidationError):
        RepoCreateRequest(repo_url="https://github.com/pallets/flask.git", branch="")
    with pytest.raises(ValidationError):
        RepoCreateRequest(repo_url="https://github.com/pallets/flask.git", branch="   ")


def test_ask_llm_for_json_respects_include_llm_false():
    from app.agents.v2.llm_helper import ask_llm_for_json, clear_run_context, set_run_context

    set_run_context("r-nollm", include_llm=False)
    try:
        with patch("app.agents.v2.llm_helper.get_chat_provider") as mock_prov:
            res = ask_llm_for_json("repository_intelligence", "sys", "ctx", fallback={"ok": True}, repo_id="r-nollm")
            assert res == {"ok": True}
            mock_prov.assert_not_called()
    finally:
        clear_run_context("r-nollm")


def test_analysis_versions_bumped_to_v8():
    from app.api.v1.agents import AGENT_ANALYSIS_VERSION
    from app.api.v1.blueprint import BLUEPRINT_ANALYSIS_VERSION
    from app.services.ask_repo_pipeline import _ASK_CACHE_VERSION
    from app.services.canonical_intelligence import SCHEMA_VERSION

    assert SCHEMA_VERSION == "2026.12.v8"
    assert AGENT_ANALYSIS_VERSION == "2026.12.v8"
    assert _ASK_CACHE_VERSION == "v8"
    assert BLUEPRINT_ANALYSIS_VERSION == "8"


@pytest.mark.parametrize("expected_branch", ["main", "master", "develop", "release/v2.0"])
def test_resolve_default_branch_supports_arbitrary_default(expected_branch: str):
    fake_proc = subprocess.CompletedProcess(
        args=["git", "ls-remote"],
        returncode=0,
        stdout=f"ref: refs/heads/{expected_branch}\tHEAD\n0123456789abcdef\tHEAD\n",
        stderr="",
    )
    with patch("app.utils.git_utils._validate_public_network_host"), patch(
        "app.utils.git_utils.subprocess.run", return_value=fake_proc
    ) as mock_run:
        got = resolve_default_branch("https://github.com/example/repo.git")
        assert got == expected_branch
        args, kwargs = mock_run.call_args
        assert kwargs.get("shell") is False
        assert "--" in args[0]
        assert kwargs.get("timeout") == 15


def test_resolve_default_branch_no_silent_main_fallback():
    # Remote HEAD symref absent -> MUST raise ValueError, never return 'main'
    fake_proc = subprocess.CompletedProcess(
        args=["git", "ls-remote"], returncode=0, stdout="0123456789abcdef\tHEAD\n", stderr=""
    )
    with patch("app.utils.git_utils._validate_public_network_host"), patch(
        "app.utils.git_utils.subprocess.run", return_value=fake_proc
    ):
        with pytest.raises(ValueError, match="Could not determine default branch"):
            resolve_default_branch("https://github.com/example/detached.git")


def test_resolve_default_branch_blocks_unsafe_urls():
    for bad in [
        "file:///etc/passwd",
        "https://user:secret@github.com/a/b.git",
        "-oProxyCommand=id",
        "http://127.0.0.1/repo.git",
        "http://169.254.169.254/latest/meta-data",
    ]:
        with pytest.raises(ValueError):
            resolve_default_branch(bad)


def test_resolve_default_branch_rejects_malicious_symref():
    fake_proc = subprocess.CompletedProcess(
        args=["git", "ls-remote"],
        returncode=0,
        stdout="ref: refs/heads/--upload-pack=evil\tHEAD\n",
        stderr="",
    )
    with patch("app.utils.git_utils._validate_public_network_host"), patch(
        "app.utils.git_utils.subprocess.run", return_value=fake_proc
    ):
        with pytest.raises(ValueError, match="invalid default branch"):
            resolve_default_branch("https://github.com/example/repo.git")


# ── Task 2: Failed ingestion & bounded retries ───────────────────────────────

def test_github_dual_line_404_classified_as_not_found():
    stderr = (
        "remote: Repository not found.\n"
        "fatal: Authentication failed for 'https://github.com/u/missing.git/'"
    )
    msg = _classify_clone_error(stderr, "https://github.com/u/missing.git")
    assert "Repository not found" in msg
    assert classify_failure(msg) == "not_found"
    assert classify_failure(stderr) == "not_found"


@pytest.mark.parametrize(
    "err,expected",
    [
        ("Repository URL points to a disallowed internal host.", "ssrf"),
        ("Invalid repository URL scheme 'file'", "invalid_url"),
        ("Repository exceeds maximum allowed size of 500 MB.", "size_limit"),
        ("Repository host could not be resolved", "dns"),
        ("Requested branch or tag 'nope' was not found", "not_found"),
        ("Authentication required — set GITHUB_TOKEN", "auth"),
    ],
)
def test_terminal_failure_types_fast_fail(err: str, expected: str):
    ft = classify_failure(err)
    assert ft == expected
    assert ft in _TERMINAL


def test_bounded_retry_configuration():
    assert MAX_RETRIES == 2
    h = IndexingHealer(MagicMock())
    assert h._backoff_delay(0) == 5
    assert h._backoff_delay(1) == 15
    assert h._backoff_delay(5) == 15


def test_handle_stage_error_aborts_on_deleted_repo():
    from app.workers.tasks_ingest import _handle_stage_error

    db = MagicMock()
    db.get.return_value = None  # Repo deleted mid-flight
    orch = MagicMock()
    res = _handle_stage_error(db, orch, MagicMock(), "deleted-id", "job-1", "clone", ValueError("boom"))
    assert res["status"] == "cancelled"
    orch.mark_stage_failed.assert_not_called()


# ── Task 4: Agent fixes ──────────────────────────────────────────────────────

def test_performance_agent_classifies_write_in_loop_as_medium():
    from app.agents.v2.performance_agent import _analyze_python_perf_ast

    code = """
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

async def persist(db, items):
    for item in items:
        stmt = sqlite_insert(Model).values(id=item["id"]).on_conflict_do_update(
            index_elements=["id"], set_={"id": item["id"]}
        )
        await db.execute(stmt)
"""
    findings = _analyze_python_perf_ast(code, "backend/graph/workflow.py")
    assert len(findings) == 1
    assert findings[0].severity == "medium"
    assert "write/upsert" in findings[0].finding.lower()
    assert "not runtime-confirmed" in findings[0].evidence[0].reason.lower()


# ── Task 6: Adversarial claim_validator.py typed evidence gates ──────────────

def _make_ctx(ev_items: list[tuple[str, str, int, int, str, str]]) -> tuple[EvidencePackContext, list[Evidence]]:
    """Build EvidencePackContext from (id, file, line, line_end, content, snippet)."""
    refs: list[EvidenceRef] = []
    gated: list[Evidence] = []
    cmap: dict[str, str] = {}
    for idx, (eid, fpath, ls, le, content, _snip) in enumerate(ev_items, 1):
        refs.append(
            EvidenceRef(
                evidence_id=eid,
                source_type=EvidenceSourceType.AST,
                file=fpath,
                line=ls,
                line_end=le,
                symbol="sym",
                status=EvidenceStatus.VERIFIED,
                relevance_score=0.9,
            )
        )
        gated.append(
            Evidence(
                evidence_id=eid,
                source="ast",
                retrieval_method="exact",
                content=content,
                file=fpath,
                line_start=ls,
                line_end=le,
                provenance_status="VERIFIED",
                score=0.9,
            )
        )
        cmap[eid] = f"[E{idx}]"
    pack = EvidencePack(query="test", intents=[], evidence_refs=refs, verified_count=len(refs), total_evidence=len(refs))
    return EvidencePackContext(pack=pack, citation_map=cmap, formatted_evidence="", retrieval_priority="verified_first"), gated


def test_claim_validator_adversarial_gates():
    v = DeterministicClaimValidator()

    # 1. Wrong HTTP method (claim POST, source has GET)
    ctx, gated = _make_ctx([("e1", "routes.py", 1, 5, "@router.get('/api/sessions')\ndef list_sessions(): pass", "")])
    r = v.validate("", [{"text": "POST /api/sessions creates a session", "state": "FACT", "evidence": [{"file": "routes.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 2. Wrong router prefix (claim /v2/sessions, source has /api/v1/sessions)
    ctx, gated = _make_ctx([("e2", "routes.py", 1, 5, "@router.post('/api/v1/sessions')\ndef create(): pass", "")])
    r = v.validate("", [{"text": "POST /v2/sessions creates a session", "state": "FACT", "evidence": [{"file": "routes.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 3. Inactive DB config default string -> rejected for active usage claim
    ctx, gated = _make_ctx([("e3", "config.py", 1, 3, "REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')", "")])
    r = v.validate("", [{"text": "The application uses Redis as an active cache", "state": "FACT", "evidence": [{"file": "config.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 4. Commented-out DB import -> rejected
    ctx, gated = _make_ctx([("e4", "db.py", 1, 3, "# import psycopg2\n# connect postgresql", "")])
    r = v.validate("", [{"text": "The backend uses PostgreSQL", "state": "FACT", "evidence": [{"file": "db.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 5. Contradictory source statement -> rejected
    ctx, gated = _make_ctx([("e5", "db.py", 1, 4, "import redis\n# Redis is disabled and does not use cache here\nDISABLED = True", "")])
    r = v.validate("", [{"text": "The backend uses Redis", "state": "FACT", "evidence": [{"file": "db.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 6. Keywords in unrelated doc/log/data file -> rejected for endpoint/DB claims
    ctx, gated = _make_ctx([("e6", "backend/data/research_runs/1/documents.json", 1, 2, "POST /api/sessions postgresql redis", "")])
    r = v.validate("", [{"text": "POST /api/sessions uses PostgreSQL", "state": "FACT", "evidence": [{"file": "backend/data/research_runs/1/documents.json"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 7. Generated summary pseudo-file `[Blueprint APIs]` -> rejected (no circular verification!)
    ctx, gated = _make_ctx([("e7", "[Blueprint APIs]", 1, 1, "POST /api/sessions", "")])
    r = v.validate("", [{"text": "POST /api/sessions exists", "state": "FACT", "evidence": [{"file": "[Blueprint APIs]"}]}], ctx, gated)
    assert r.validated_claims[0].provenance == EvidenceStatus.UNKNOWN

    # 8. Line range beyond actual file length -> rejected
    ctx, gated = _make_ctx([("e8", "short.py", 50, 60, "import sqlite3", "")])
    r = v.validate(
        "",
        [{"text": "Uses SQLite", "state": "FACT", "evidence": [{"file": "short.py", "line": 50, "line_end": 60}]}],
        ctx,
        gated,
        file_line_counts={"short.py": 12},
    )
    assert r.validated_claims[0].provenance == EvidenceStatus.UNKNOWN

    # 9. Wrong repository ID citation -> rejected
    ctx, gated = _make_ctx([("e9", "db.py", 1, 2, "import sqlite3", "")])
    r = v.validate(
        "",
        [{"text": "Uses SQLite", "state": "FACT", "evidence": [{"file": "db.py", "repository_id": "other-repo"}]}],
        ctx,
        gated,
        expected_repo_id="my-repo",
    )
    assert r.validated_claims[0].provenance == EvidenceStatus.UNKNOWN

    # 10. Stale commit SHA citation -> rejected
    ctx, gated = _make_ctx([("e10", "db.py", 1, 2, "import sqlite3", "")])
    r = v.validate(
        "",
        [{"text": "Uses SQLite", "state": "FACT", "evidence": [{"file": "db.py", "commit_sha": "oldsha123"}]}],
        ctx,
        gated,
        expected_commit_sha="newsha456",
    )
    assert r.validated_claims[0].provenance == EvidenceStatus.UNKNOWN

    # 11. Valid mock.patch rejected as HTTP PATCH route
    ctx, gated = _make_ctx([("e11", "test_x.py", 1, 2, "from unittest.mock import patch\n@patch('psutil.virtual_memory')\ndef t(): pass", "")])
    r = v.validate("", [{"text": "PATCH /virtual_memory endpoint", "state": "FACT", "evidence": [{"file": "test_x.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED

    # 12. Valid execution claim with no call/edge (import-only) -> rejected
    ctx, gated = _make_ctx([("e12", "mod.py", 1, 2, "import os\nimport sys", "")])
    r = v.validate("", [{"text": "Workflow transitions from mod to handler", "state": "FACT", "evidence": [{"file": "mod.py"}]}], ctx, gated)
    assert r.validated_claims[0].provenance != EvidenceStatus.VERIFIED
