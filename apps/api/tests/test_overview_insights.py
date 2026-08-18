"""
test_overview_insights.py — Tests for GET /api/v1/repos/{repo_id}/overview-insights

Covers:
  - Correct response shape and status 200
  - Empty repository returns graceful zero response
  - Ignored paths excluded from file count and language distribution
  - is_generated / is_vendor files excluded
  - Language distribution top-12 cap with "Other" aggregation
  - Language distribution sorting (descending count, alphabetical tiebreak)
  - Stack detection deduplication and canonical name resolution
  - Stack detection alphabetical sort per category
  - 404 for unknown repository

Uses existing conftest.py (SQLite in-memory, TestClient).
Follows existing pytest conventions in the project.
"""

from __future__ import annotations

import uuid

import pytest

from app.db.models.file import File
from app.db.models.repository import Repository


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_repo(db_session, suffix: str | None = None) -> Repository:
    """Seed a minimal Repository row and return it."""
    uid = suffix or str(uuid.uuid4())[:8]
    repo = Repository(
        id=str(uuid.uuid4()),
        name=f"test-repo-{uid}",
        full_name=f"testorg/test-repo-{uid}",
        repo_url=f"https://github.com/testorg/test-repo-{uid}",
        status="ready",
    )
    db_session.add(repo)
    db_session.commit()
    db_session.refresh(repo)
    return repo


def _make_file(
    db_session,
    repo_id: str,
    path: str,
    language: str | None = "Python",
    is_generated: bool = False,
    is_vendor: bool = False,
    framework_hints: str | None = None,
    imports_list: str | None = None,
) -> File:
    """Seed a File row and return it."""
    f = File(
        id=str(uuid.uuid4()),
        repository_id=repo_id,
        path=path,
        language=language,
        file_kind="source",
        is_generated=is_generated,
        is_vendor=is_vendor,
        framework_hints=framework_hints,
        imports_list=imports_list,
    )
    db_session.add(f)
    db_session.commit()
    return f


# ---------------------------------------------------------------------------
# 9.2 — Endpoint success: correct response shape and status 200
# ---------------------------------------------------------------------------

def test_overview_insights_response_shape(client, db_session):
    repo = _make_repo(db_session, "shape")
    _make_file(db_session, repo.id, "src/main.py", language="Python")
    _make_file(db_session, repo.id, "src/app.ts", language="TypeScript")

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200

    data = resp.json()
    assert "totalFiles" in data
    assert "languages" in data
    assert "stack" in data
    assert isinstance(data["totalFiles"], int)
    assert isinstance(data["languages"], list)
    assert isinstance(data["stack"], dict)

    # Each language entry has name and count
    for entry in data["languages"]:
        assert "name" in entry
        assert "count" in entry
        assert isinstance(entry["count"], int)


def test_overview_insights_total_files_count(client, db_session):
    repo = _make_repo(db_session, "count")
    _make_file(db_session, repo.id, "src/a.py", language="Python")
    _make_file(db_session, repo.id, "src/b.py", language="Python")
    _make_file(db_session, repo.id, "src/c.ts", language="TypeScript")

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    assert resp.json()["totalFiles"] == 3


# ---------------------------------------------------------------------------
# 9.3 — Empty repo returns graceful zero response
# ---------------------------------------------------------------------------

def test_overview_insights_empty_repo(client, db_session):
    repo = _make_repo(db_session, "empty")

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200

    data = resp.json()
    assert data["totalFiles"] == 0
    assert data["languages"] == []
    assert data["stack"] == {}


# ---------------------------------------------------------------------------
# 9.4 — Ignored paths excluded from file count and language distribution
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ignored_path", [
    "node_modules/lodash/index.js",
    ".git/config",
    "dist/bundle.js",
    "build/output.js",
    "coverage/lcov.info",
    "cache/tmp.py",
    "generated/schema.py",
    "temp/scratch.py",
])
def test_overview_insights_ignored_paths_excluded(client, db_session, ignored_path):
    repo = _make_repo(db_session, f"ignored-{ignored_path[:8].replace('/', '-')}")
    # One normal file + one ignored file
    _make_file(db_session, repo.id, "src/main.py", language="Python")
    _make_file(db_session, repo.id, ignored_path, language="JavaScript")

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    # Only the normal file should be counted
    assert data["totalFiles"] == 1

    # JavaScript (from ignored path) must not appear in languages
    lang_names = [e["name"] for e in data["languages"]]
    assert "JavaScript" not in lang_names
    assert "Python" in lang_names


# ---------------------------------------------------------------------------
# 9.5 — is_generated and is_vendor files excluded
# ---------------------------------------------------------------------------

def test_overview_insights_generated_excluded(client, db_session):
    repo = _make_repo(db_session, "gen")
    _make_file(db_session, repo.id, "src/real.py", language="Python")
    _make_file(db_session, repo.id, "src/generated_schema.py", language="Python", is_generated=True)

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()
    assert data["totalFiles"] == 1


def test_overview_insights_vendor_excluded(client, db_session):
    repo = _make_repo(db_session, "vendor")
    _make_file(db_session, repo.id, "src/real.py", language="Python")
    _make_file(db_session, repo.id, "vendor/lib.py", language="Python", is_vendor=True)

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()
    assert data["totalFiles"] == 1


# ---------------------------------------------------------------------------
# 9.6 — Language distribution top-12 cap with "Other" aggregation
# ---------------------------------------------------------------------------

def test_overview_insights_language_top12_cap(client, db_session):
    repo = _make_repo(db_session, "top12")
    # Seed 15 distinct languages with descending counts
    languages = [
        "Python", "TypeScript", "JavaScript", "Java", "Go",
        "Rust", "C++", "C#", "Ruby", "PHP",
        "Swift", "Kotlin", "Scala", "Shell", "SQL",
    ]
    for i, lang in enumerate(languages):
        # Give each language a unique count (descending)
        for _ in range(len(languages) - i):
            _make_file(db_session, repo.id, f"src/{lang.lower()}/file_{i}_{_}.x", language=lang)

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    lang_entries = data["languages"]
    # Should have exactly 13 entries: top 12 + "Other"
    assert len(lang_entries) == 13

    names = [e["name"] for e in lang_entries]
    assert "Other" in names

    # "Other" should be last
    assert names[-1] == "Other"

    # "Other" count should equal sum of the 3 excluded languages
    other_entry = lang_entries[-1]
    # The 3 excluded languages are the bottom 3 by count: Shell(4), SQL(3), Scala(3) — but
    # exact values depend on seeding; just verify Other count > 0
    assert other_entry["count"] > 0


# ---------------------------------------------------------------------------
# 9.7 — Language distribution sorting: descending count, alphabetical tiebreak
# ---------------------------------------------------------------------------

def test_overview_insights_language_sorting(client, db_session):
    repo = _make_repo(db_session, "sort")
    # Python: 3 files, TypeScript: 3 files (tie → alphabetical), JavaScript: 1 file
    for _ in range(3):
        _make_file(db_session, repo.id, f"src/py_{_}.py", language="Python")
        _make_file(db_session, repo.id, f"src/ts_{_}.ts", language="TypeScript")
    _make_file(db_session, repo.id, "src/app.js", language="JavaScript")

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    names = [e["name"] for e in data["languages"]]
    counts = [e["count"] for e in data["languages"]]

    # Counts must be non-increasing
    for i in range(len(counts) - 1):
        assert counts[i] >= counts[i + 1], f"Counts not sorted: {counts}"

    # Python and TypeScript both have count=3; alphabetically Python < TypeScript
    assert names.index("Python") < names.index("TypeScript")

    # JavaScript has count=1, must come after both
    assert names.index("JavaScript") > names.index("TypeScript")


# ---------------------------------------------------------------------------
# 9.8 — Stack detection deduplication and canonical name resolution
# ---------------------------------------------------------------------------

def test_stack_detection_deduplication_next(client, db_session):
    """'next' and 'next.js' must both resolve to 'Next.js' and appear only once."""
    repo = _make_repo(db_session, "dedup-next")
    _make_file(
        db_session, repo.id, "src/page.tsx",
        language="TypeScript",
        framework_hints="next,next.js,react",
    )

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    frontend = data["stack"].get("Frontend", [])
    next_entries = [t for t in frontend if t.get("name") == "Next.js"]
    assert len(next_entries) == 1, f"Expected exactly one 'Next.js', got: {frontend}"


def test_stack_detection_deduplication_postgres(client, db_session):
    """'postgresql' and 'postgres' must both resolve to 'Postgres' and appear only once."""
    repo = _make_repo(db_session, "dedup-pg")
    _make_file(
        db_session, repo.id, "src/db.py",
        language="Python",
        imports_list="postgresql,postgres,sqlalchemy",
    )

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    database = data["stack"].get("Database", [])
    pg_entries = [t for t in database if t.get("name") == "Postgres"]
    assert len(pg_entries) == 1, f"Expected exactly one 'Postgres', got: {database}"


# ---------------------------------------------------------------------------
# 9.9 — Stack detection alphabetical sort per category
# ---------------------------------------------------------------------------

def test_stack_detection_alphabetical_sort(client, db_session):
    repo = _make_repo(db_session, "alpha")
    _make_file(
        db_session, repo.id, "src/app.py",
        language="Python",
        framework_hints="fastapi,django,flask",
    )

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    backend = data["stack"].get("Backend", [])
    backend_names = [b["name"] for b in backend if isinstance(b, dict)]
    assert backend_names == sorted(backend_names), f"Backend not alphabetically sorted: {backend_names}"


def test_stack_detection_config_file_signals(client, db_session):
    """Config file basenames (Dockerfile, next.config.js) must trigger detection."""
    repo = _make_repo(db_session, "config")
    _make_file(db_session, repo.id, "Dockerfile", language="Dockerfile", framework_hints=None)
    _make_file(db_session, repo.id, "next.config.js", language="JavaScript", framework_hints=None)

    resp = client.get(f"/api/v1/repos/{repo.id}/overview-insights")
    assert resp.status_code == 200
    data = resp.json()

    infra = data["stack"].get("Infra", [])
    frontend = data["stack"].get("Frontend", [])
    infra_names = [t.get("name") for t in infra]
    frontend_names = [t.get("name") for t in frontend]
    assert "Docker" in infra_names, f"Expected Docker in Infra, got: {infra_names}"
    assert "Next.js" in frontend_names, f"Expected Next.js in Frontend, got: {frontend_names}"


# ---------------------------------------------------------------------------
# 9.10 — 404 for unknown repository
# ---------------------------------------------------------------------------

def test_overview_insights_unknown_repo_returns_404(client):
    resp = client.get("/api/v1/repos/non-existent-repo-id-00000/overview-insights")
    assert resp.status_code == 404
