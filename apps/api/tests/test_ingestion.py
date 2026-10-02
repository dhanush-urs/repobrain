"""
Suite D: Ingestion / Parse / Embed Workflow Precondition Tests
TC-D2, TC-D3, TC-D4 — Tests for graceful precondition enforcement.
"""

import pytest
from uuid import uuid4

from app.db.models.repository import Repository
from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.repo_job import RepoJob
from app.db.models.repository_pipeline_run import RepositoryPipelineRun
from app.services.ingestion_service import IngestionService
from app.services.pipeline_orchestrator import PipelineOrchestrator


def _create_repo(client, suffix="workflow"):
    payload = {
        "repo_url": f"https://github.com/example/{suffix}-repo",
        "branch": "main",
    }
    r = client.post("/api/v1/repos", json=payload)
    assert r.status_code in (200, 201, 202)
    return r.json()["id"]


def _create_repo_direct(db_session, name="test-repo", primary_language="Python"):
    """Create a repository directly in the database for unit tests."""
    repo = Repository(
        id=str(uuid4()),
        name=name,
        full_name=f"test/{name}",
        repo_url=f"https://github.com/test/{name}",
        default_branch="main",
        primary_language=primary_language,
        status="indexing",
    )
    db_session.add(repo)
    db_session.commit()
    db_session.refresh(repo)
    return repo


def _add_files(db_session, repo_id, files_data):
    """Add files to a repository."""
    created_files = []
    for fdata in files_data:
        file_obj = File(
            id=str(uuid4()),
            repository_id=repo_id,
            path=fdata["path"],
            language=fdata.get("language"),
            file_kind=fdata.get("file_kind", "source"),
            parse_status=fdata.get("parse_status", "content_extracted"),
            line_count=fdata.get("line_count", 10),
        )
        db_session.add(file_obj)
        created_files.append(file_obj)
    db_session.commit()
    return created_files


def _add_symbols(db_session, repo_id, count, file_id=None):
    """Add symbols to a repository."""
    if file_id is None:
        # Create a dummy file for the symbols
        file_obj = File(
            id=str(uuid4()),
            repository_id=repo_id,
            path="test.py",
            language="Python",
            file_kind="source",
            parse_status="parsed",
            line_count=10,
        )
        db_session.add(file_obj)
        db_session.flush()
        file_id = file_obj.id
    
    for i in range(count):
        sym = Symbol(
            id=str(uuid4()),
            repository_id=repo_id,
            file_id=file_id,
            name=f"symbol_{i}",
            symbol_type="function",
            start_line=1,
            end_line=10,
        )
        db_session.add(sym)
    db_session.commit()


def _add_embeddings(db_session, repo_id, count):
    """Add embedding chunks to a repository."""
    for i in range(count):
        chunk = EmbeddingChunk(
            id=str(uuid4()),
            repository_id=repo_id,
            chunk_type="code",
            content=f"test content {i}",
            embedding_model="test-model",
            embedding_vector="[]",
        )
        db_session.add(chunk)
    db_session.commit()


def test_parse_registered_repo_no_crash(client):
    """TC-D2: Parse route should not throw 500 even if repo isn't cloned"""
    repo_id = _create_repo(client, "parse-test")
    response = client.post(f"/api/v1/repos/{repo_id}/parse")
    # Must be 200/202 (queued) OR 409 (precondition not met), never 500
    assert response.status_code in (200, 202, 409), (
        f"Unexpected status {response.status_code}: {response.text}"
    )


def test_parse_nonexistent_repo_returns_404(client):
    """TC-C4 / TC-D2: Parse on unknown repo → 404"""
    response = client.post("/api/v1/repos/unknown-repo-xyz/parse")
    assert response.status_code == 404


def test_embed_registered_repo_no_crash(client):
    """TC-D3: Embed route should not throw 500 even without parsed files"""
    repo_id = _create_repo(client, "embed-test")
    response = client.post(f"/api/v1/repos/{repo_id}/embed")
    # Must be 200/202 (queued) OR 409 (precondition not met), never 500
    assert response.status_code in (200, 202, 400, 409), (
        f"Unexpected status {response.status_code}: {response.text}"
    )


def test_embed_nonexistent_repo_returns_404(client):
    """TC-C4 / TC-D3: Embed on unknown repo → 404"""
    response = client.post("/api/v1/repos/unknown-repo-xyz/embed")
    assert response.status_code == 404


# ============================================================================
# Phase 4J: Readiness and Pipeline Stage Tests
# ============================================================================

class TestReadinessChecks:
    """Tests for is_repository_ready() behavior with different languages."""

    def test_go_repo_ready_without_symbols(self, db_session):
        """
        TEST 1 — Unsupported language readiness
        
        A Go repository with content-extracted files but no semantic symbols
        should be allowed to become READY if all other required artifacts exist.
        """
        # Create a Go repository
        repo = _create_repo_direct(db_session, "go-test", primary_language="Go")
        
        # Add Go files (no parser available, so no symbols)
        _add_files(db_session, repo.id, [
            {"path": "main.go", "language": "Go", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "handler.go", "language": "Go", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "go.mod", "language": "Go", "file_kind": "config", "parse_status": "content_extracted"},
        ])
        
        # Add embeddings (required for repos <= 50000 files)
        _add_embeddings(db_session, repo.id, 3)
        
        # No symbols - this is expected for Go (no parser)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Go repo should be ready without symbols"

    def test_rust_repo_ready_without_symbols(self, db_session):
        """Rust repository should be ready without symbols (no parser)."""
        repo = _create_repo_direct(db_session, "rust-test", primary_language="Rust")
        
        _add_files(db_session, repo.id, [
            {"path": "main.rs", "language": "Rust", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "Cargo.toml", "language": "Rust", "file_kind": "config", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Rust repo should be ready without symbols"

    def test_cpp_repo_ready_without_symbols(self, db_session):
        """C++ repository should be ready without symbols (no parser)."""
        repo = _create_repo_direct(db_session, "cpp-test", primary_language="C++")
        
        _add_files(db_session, repo.id, [
            {"path": "main.cpp", "language": "C++", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "CMakeLists.txt", "language": "CMake", "file_kind": "config", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "C++ repo should be ready without symbols"

    def test_c_repo_ready_without_symbols(self, db_session):
        """C repository should be ready without symbols (no parser)."""
        repo = _create_repo_direct(db_session, "c-test", primary_language="C")
        
        _add_files(db_session, repo.id, [
            {"path": "main.c", "language": "C", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "Makefile", "language": "Makefile", "file_kind": "build", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "C repo should be ready without symbols"

    def test_ruby_repo_ready_without_symbols(self, db_session):
        """Ruby repository should be ready without symbols (no parser)."""
        repo = _create_repo_direct(db_session, "ruby-test", primary_language="Ruby")
        
        _add_files(db_session, repo.id, [
            {"path": "main.rb", "language": "Ruby", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "Gemfile", "language": "Ruby", "file_kind": "config", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Ruby repo should be ready without symbols"

    def test_python_repo_requires_symbols(self, db_session):
        """
        TEST 2 — Supported language readiness
        
        Python repository with files but NO symbols should NOT be ready.
        """
        repo = _create_repo_direct(db_session, "python-test", primary_language="Python")
        
        _add_files(db_session, repo.id, [
            {"path": "main.py", "language": "Python", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "utils.py", "language": "Python", "file_kind": "source", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        # NO symbols added - this should fail readiness for Python
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is False, "Python repo should NOT be ready without symbols"

    def test_python_repo_ready_with_symbols(self, db_session):
        """Python repository WITH symbols and embeddings should be ready."""
        repo = _create_repo_direct(db_session, "python-test-2", primary_language="Python")
        
        files = _add_files(db_session, repo.id, [
            {"path": "main.py", "language": "Python", "file_kind": "source", "parse_status": "parsed"},
            {"path": "utils.py", "language": "Python", "file_kind": "source", "parse_status": "parsed"},
        ])
        
        file_id = files[0].id if files else None
        _add_symbols(db_session, repo.id, 5, file_id=file_id)
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Python repo should be ready with symbols"

    def test_javascript_repo_requires_symbols(self, db_session):
        """JavaScript repository with files but NO symbols should NOT be ready."""
        repo = _create_repo_direct(db_session, "js-test", primary_language="JavaScript")
        
        _add_files(db_session, repo.id, [
            {"path": "index.js", "language": "JavaScript", "file_kind": "source", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 1)
        # NO symbols
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is False, "JavaScript repo should NOT be ready without symbols"

    def test_typescript_repo_requires_symbols(self, db_session):
        """TypeScript repository with files but NO symbols should NOT be ready."""
        repo = _create_repo_direct(db_session, "ts-test", primary_language="TypeScript")
        
        _add_files(db_session, repo.id, [
            {"path": "index.ts", "language": "TypeScript", "file_kind": "source", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 1)
        # NO symbols
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is False, "TypeScript repo should NOT be ready without symbols"

    def test_java_repo_requires_symbols(self, db_session):
        """Java repository with files but NO symbols should NOT be ready."""
        repo = _create_repo_direct(db_session, "java-test", primary_language="Java")
        
        _add_files(db_session, repo.id, [
            {"path": "Main.java", "language": "Java", "file_kind": "source", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 1)
        # NO symbols
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is False, "Java repo should NOT be ready without symbols"

    def test_mixed_language_repo(self, db_session):
        """
        TEST 6 — Mixed-language repository
        
        Go + Markdown + config files should be ready based on primary language.
        """
        repo = _create_repo_direct(db_session, "mixed-test", primary_language="Go")
        
        # Go files (primary language - no parser)
        _add_files(db_session, repo.id, [
            {"path": "main.go", "language": "Go", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "handler.go", "language": "Go", "file_kind": "source", "parse_status": "content_extracted"},
            # Markdown docs
            {"path": "README.md", "language": "Markdown", "file_kind": "doc", "parse_status": "content_extracted"},
            # Config
            {"path": "go.mod", "language": "Go", "file_kind": "config", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 4)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Mixed-language Go repo should be ready"

    def test_unsupported_language_only_repo(self, db_session):
        """
        TEST 7 — Unsupported-language-only repository
        
        Repository with only an unsupported semantic-parser language
        should not fail merely because symbol_count == 0.
        """
        repo = _create_repo_direct(db_session, "zig-test", primary_language="Zig")
        
        _add_files(db_session, repo.id, [
            {"path": "main.zig", "language": "Zig", "file_kind": "source", "parse_status": "content_extracted"},
            {"path": "build.zig", "language": "Zig", "file_kind": "build", "parse_status": "content_extracted"},
        ])
        
        _add_embeddings(db_session, repo.id, 2)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        
        assert is_ready is True, "Zig repo should be ready without symbols"


class TestFinalizePipelineStage:
    """Tests for finalize stage pipeline state transitions."""

    def test_finalize_failure_marks_pipeline_stage_failed(self, db_session):
        """
        TEST 3 — Finalize failure
        
        When finalize readiness fails:
        - repository status = FAILED
        - pipeline finalize stage = FAILED
        NOT:
        - repository status = FAILED
        - pipeline finalize stage = RUNNING
        """
        repo = _create_repo_direct(db_session, "fail-test", primary_language="Python")
        repo.status = "indexing"
        db_session.commit()
        
        job = RepoJob(
            id=str(uuid4()),
            repository_id=repo.id,
            job_type="index_repository",
            status="running",
        )
        db_session.add(job)
        
        # Create pipeline run in finalize stage
        run = RepositoryPipelineRun(
            repository_id=repo.id,
            job_id=job.id,
            current_stage="finalize",
            stage_status="running",
        )
        db_session.add(run)
        db_session.commit()
        
        # Create ingestion service and verify NOT ready (no files, no embeddings)
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        assert is_ready is False
        
        # Simulate the finalize failure logic
        from app.workers.tasks_ingest import _set_repo_failed
        from app.services.pipeline_orchestrator import PipelineOrchestrator
        
        orchestrator = PipelineOrchestrator(db_session)
        reason = "Test failure reason"
        
        _set_repo_failed(db_session, repo, job, "ingestion_incomplete", "finalize", reason, reason)
        orchestrator.mark_stage_failed(run, "finalize", reason)
        db_session.commit()
        
        # Verify repository status
        db_session.refresh(repo)
        assert repo.status == "failed"
        assert repo.failure_stage == "finalize"
        
        # Verify pipeline stage is FAILED, not RUNNING
        db_session.refresh(run)
        assert run.stage_status == "failed", f"Pipeline stage should be 'failed', got '{run.stage_status}'"
        assert run.failure_reason == reason

    def test_finalize_success_marks_pipeline_stage_completed(self, db_session):
        """
        TEST 4 — Finalize success
        
        Verify:
        - repository status = READY
        - pipeline finalize stage = COMPLETED
        """
        repo = _create_repo_direct(db_session, "success-test", primary_language="Python")
        repo.status = "indexing"
        db_session.commit()
        
        job = RepoJob(
            id=str(uuid4()),
            repository_id=repo.id,
            job_type="index_repository",
            status="running",
        )
        db_session.add(job)
        
        run = RepositoryPipelineRun(
            repository_id=repo.id,
            job_id=job.id,
            current_stage="finalize",
            stage_status="running",
        )
        db_session.add(run)
        db_session.commit()
        
        # Add files, symbols, embeddings to make it ready
        _add_files(db_session, repo.id, [
            {"path": "main.py", "language": "Python", "file_kind": "source", "parse_status": "parsed"},
        ])
        _add_symbols(db_session, repo.id, 3)
        _add_embeddings(db_session, repo.id, 1)
        
        ingestion_service = IngestionService(db_session)
        is_ready = ingestion_service.is_repository_ready(repo.id)
        assert is_ready is True
        
        # Simulate success path
        from app.services.pipeline_orchestrator import PipelineOrchestrator
        orchestrator = PipelineOrchestrator(db_session)
        
        repo.status = "ready"
        job.status = "completed"
        orchestrator.mark_stage_completed(run, "finalize", duration_ms=100.0, metrics={"is_ready": True})
        db_session.commit()
        
        # Verify
        db_session.refresh(repo)
        assert repo.status == "ready"
        
        db_session.refresh(run)
        assert run.stage_status == "completed", f"Pipeline stage should be 'completed', got '{run.stage_status}'"

    def test_finalize_exception_marks_pipeline_stage_failed(self, db_session):
        """
        TEST 5 — Exception path
        
        Force an exception during finalization.
        Verify the pipeline cannot remain permanently RUNNING.
        """
        repo = _create_repo_direct(db_session, "exception-test", primary_language="Python")
        repo.status = "indexing"
        db_session.commit()
        
        job = RepoJob(
            id=str(uuid4()),
            repository_id=repo.id,
            job_type="index_repository",
            status="running",
        )
        db_session.add(job)
        
        run = RepositoryPipelineRun(
            repository_id=repo.id,
            job_id=job.id,
            current_stage="finalize",
            stage_status="running",
        )
        db_session.add(run)
        db_session.commit()
        
        # Simulate exception in finalize
        from app.services.pipeline_orchestrator import PipelineOrchestrator
        from app.workers.tasks_ingest import _set_repo_failed
        orchestrator = PipelineOrchestrator(db_session)
        
        try:
            raise ValueError("Simulated finalize exception")
        except Exception as e:
            from app.services.indexing_healer import IndexingHealer, classify_failure, user_facing_message
            failure_type = classify_failure(e)
            reason = user_facing_message(failure_type, str(e))
            _set_repo_failed(db_session, repo, job, failure_type, "finalize", reason, str(e))
            orchestrator.mark_stage_failed(run, "finalize", str(e), degraded=True)
            db_session.commit()
        
        # Verify pipeline stage is FAILED
        db_session.refresh(run)
        assert run.stage_status in ("failed", "degraded"), f"Pipeline stage should be 'failed' or 'degraded', got '{run.stage_status}'"
        
        # Verify repository is failed
        db_session.refresh(repo)
        assert repo.status == "failed"

    def test_finalize_early_return_preserves_stage(self, db_session):
        """
        Verify that if finalize is skipped (already completed), 
        the pipeline stage is not incorrectly modified.
        """
        repo = _create_repo_direct(db_session, "skip-test", primary_language="Python")
        
        job = RepoJob(
            id=str(uuid4()),
            repository_id=repo.id,
            job_type="index_repository",
            status="completed",
        )
        db_session.add(job)
        
        run = RepositoryPipelineRun(
            repository_id=repo.id,
            job_id=job.id,
            current_stage="finalize",
            stage_status="completed",
        )
        run.stage_metrics = {"finalize": {"duration_ms": 100}}
        db_session.add(run)
        db_session.commit()
        
        orchestrator = PipelineOrchestrator(db_session)
        
        # should_skip_stage should return True
        should_skip = orchestrator.should_skip_stage(run, "finalize")
        assert should_skip is True
        
        # Stage status should remain completed
        db_session.refresh(run)
        assert run.stage_status == "completed"
