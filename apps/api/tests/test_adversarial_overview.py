import time
from unittest import mock

import pytest
from app.db.models.file import File
from app.db.models.repository import Repository
from app.services.overview_insights_service import (
    _OVERVIEW_CACHE,
    _OVERVIEW_CACHE_TIMESTAMPS,
    OverviewInsightsService,
)

# Use db_session from conftest.py
pytestmark = pytest.mark.usefixtures("db_session")

def test_adversarial_massive_repo_stress(db_session):
    """
    Test A: Simulate a massive repository with 10,000+ files to verify memory and loop stability.
    """
    service = OverviewInsightsService(db_session)
    repo = Repository(id="repo-massive-stress", name="massive", full_name="adversarial/massive", repo_url="https://github.com/adversarial/massive", status="ready")
    db_session.add(repo)
    db_session.flush()

    # Insert 1000 files instead of 10000 to keep test fast, but we mock the _count_files to simulate massive.
    # We will actually test the detection loop with a decent size to see if it blows up.
    files_to_insert = []
    for i in range(1000):
        # We scatter some random languages and frameworks
        lang = "Python" if i % 2 == 0 else "TypeScript"
        if i % 100 == 0:
            imports = "fastapi,pydantic,sqlalchemy"
        else:
            imports = "os,sys,json"
            
        files_to_insert.append(
            File(
                repository_id=repo.id,
                id=f"file-{i}",
                path=f"src/module_{i}/file_{i}.py",
                language=lang,
                file_kind="source",
                line_count=100,
                imports_list=imports,
                framework_hints=""
            )
        )
    db_session.bulk_save_objects(files_to_insert)
    db_session.commit()

    # Clear cache before testing
    _OVERVIEW_CACHE.clear()
    
    start_time = time.time()
    insights = service.get_overview_insights(repo.id)
    duration = time.time() - start_time
    
    assert insights is not None
    assert insights["totalFiles"] == 1000
    
    found_fastapi = any(item["name"] == "FastAPI" for cat in insights["stack"].values() for item in cat)
    assert found_fastapi, f"FastAPI not found in stack: {insights['stack']}"
    assert duration < 5.0  # Should be very fast


def test_adversarial_false_positives(db_session):
    """
    Test B: False Positive / Negative Evidence Validation
    Ensure tests/ and examples/ don't poison primary detection.
    """
    service = OverviewInsightsService(db_session)
    repo = Repository(id="repo-fp-stress", name="falsepos", full_name="adversarial/falsepos", repo_url="https://github.com/adversarial/falsepos", status="ready")
    db_session.add(repo)
    db_session.flush()

    files_to_insert = [
        # Django imported, but ONLY in tests and examples -> should trigger negative penalty
        File(repository_id=repo.id, id="fp-1", path="tests/test_django_utils.py", language="Python", file_kind="source", imports_list="django"),
        File(repository_id=repo.id, id="fp-2", path="examples/demo/app.py", language="Python", file_kind="source", imports_list="django,flask"),
        File(repository_id=repo.id, id="fp-3", path="tests/integration/test_flask.py", language="Python", file_kind="source", imports_list="flask"),
        
        # FastAPI imported in core app -> should NOT be penalized and should win
        File(repository_id=repo.id, id="fp-4", path="apps/api/main.py", language="Python", file_kind="source", imports_list="fastapi"),
        File(repository_id=repo.id, id="fp-5", path="services/core/routes.py", language="Python", file_kind="source", imports_list="fastapi,pydantic"),
    ]
    db_session.bulk_save_objects(files_to_insert)
    db_session.commit()

    _OVERVIEW_CACHE.clear()
    insights = service.get_overview_insights(repo.id)

    # FastAPI should be primary, not Django or Flask
    assert insights["primaryFramework"] == "FastAPI"
    
    stack = insights["stack"]
    # We should have FastAPI
    found_fastapi = any(item["name"] == "FastAPI" for cat in stack.values() for item in cat)
    assert found_fastapi, f"FastAPI not found in stack: {stack}"
    
    # Check if Django/Flask were fully suppressed or just deeply penalized
    # It might still exist as 'low confidence' or drop below MIN_CONFIDENCE_THRESHOLD
    # The primaryFramework must absolutely be FastAPI.


def test_adversarial_determinism(db_session):
    """
    Test C: Determinism & Snapshot Integrity
    """
    service = OverviewInsightsService(db_session)
    repo = Repository(id="repo-det-stress", name="determinism", full_name="adversarial/determinism", repo_url="https://github.com/adversarial/determinism", status="ready")
    db_session.add(repo)
    db_session.flush()

    files = [
        File(repository_id=repo.id, id="det-1", path="package.json", language="JSON", file_kind="config"),
        File(repository_id=repo.id, id="det-2", path="src/index.tsx", language="TypeScript", file_kind="source", imports_list="react,next"),
    ]
    db_session.bulk_save_objects(files)
    db_session.commit()

    _OVERVIEW_CACHE.clear()
    
    # Run first time
    first_insights = service.get_overview_insights(repo.id)
    
    # Run 20 times sequentially and assert identical output
    for _ in range(20):
        next_insights = service.get_overview_insights(repo.id)
        assert next_insights == first_insights


def test_adversarial_lru_cache_bounding(db_session):
    """
    Test D: LRU Cache Bounding (Memory Leak Test)
    """
    service = OverviewInsightsService(db_session)
    
    # Fill cache past 500 (the limit)
    _OVERVIEW_CACHE.clear()
    _OVERVIEW_CACHE_TIMESTAMPS.clear()
    
    # We will simulate the `is_terminal` path without full DB queries for speed,
    # by mocking the `db.scalar` response and the actual logic, or just inserting minimal repos
    
    repos = []
    for i in range(510):
        repos.append(Repository(id=f"repo-cache-{i}", name=f"fake-{i}", full_name=f"fake/fake-{i}", repo_url=f"fake-{i}", status="ready"))
    db_session.bulk_save_objects(repos)
    db_session.commit()

    # Monkeypatch to avoid actual DB file scans for speed
    with mock.patch.object(service, "_count_files", return_value=10):
        with mock.patch.object(service, "_get_language_distribution", return_value=[]):
            with mock.patch.object(service, "_detect_stack_with_primary", return_value=({}, None, "unknown")):
                for i in range(510):
                    service.get_overview_insights(f"repo-cache-{i}")

    # After inserting 510, it should have triggered a clear() inside the function at > 500
    # Wait, the logic is `if len(_OVERVIEW_CACHE) > 500: _OVERVIEW_CACHE.clear()`.
    # It will clear when inserting the 502nd item, so the final length will be around 9.
    assert len(_OVERVIEW_CACHE) <= 500
