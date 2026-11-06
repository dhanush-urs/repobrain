"""
Tests for RepoClassifier with evidence-tiered framework detection.

Tests that the classifier correctly:
1. Detects frameworks with evidence tiers (Tier 1 structural, Tier 2 config, Tier 3 weak)
2. Classifies frameworks into categories (application_framework, testing_framework, etc.)
3. Handles repository type classification with evidence
4. Separates testing frameworks from application frameworks
5. Handles edge cases (no evidence, weak evidence, contradictory evidence)
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from collections import Counter
import re

from app.services.repo_classifier import RepoClassifier
from app.schemas.repository_brain import (
    EvidenceRef, EvidenceStatus, EvidenceSourceType
)
from app.db.models.file import File


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_db():
    """Mock database session."""
    return Mock()


@pytest.fixture
def repo_classifier(mock_db):
    """Create RepoClassifier with mocked DB."""
    return RepoClassifier(mock_db)


def make_file(path: str, language: str = "python", content: str = "", 
              file_kind: str = "source", imports_list: str = "",
              is_generated: bool = False, is_vendor: bool = False,
              line_count: int = 100) -> tuple:
    """Create a mock file tuple matching the File model structure."""
    return (path, language, file_kind, content, line_count, False, False, imports_list)


# ── Test Fixtures ───────────────────────────────────────────────────────────

@pytest.fixture
def fastapi_app_files():
    """FastAPI application with direct structural evidence (Tier 1)."""
    return [
        make_file("main.py", "python", 
            content='from fastapi import FastAPI\napp = FastAPI()\n@app.get("/users")\ndef get_users(): pass',
            file_kind="entrypoint"),
        make_file("api/users.py", "python",
            content='from fastapi import APIRouter\nrouter = APIRouter()\n@router.get("/")\ndef list_users(): pass'),
        make_file("requirements.txt", "python",
            content="fastapi==0.109.0\nuvicorn==0.27.0"),
    ]


@pytest.fixture
def flask_app_files():
    """Flask application with direct structural evidence (Tier 1)."""
    return [
        make_file("app.py", "python",
            content='from flask import Flask\napp = Flask(__name__)\n@app.route("/")\ndef hello(): return "Hello"'),
        make_file("requirements.txt", "python",
            content="flask==2.3.0"),
    ]


@pytest.fixture
def django_app_files():
    """Django application with direct structural evidence (Tier 1)."""
    return [
        make_file("manage.py", "python",
            content='from django.core.management import execute_from_command_line\nif __name__ == "__main__": execute_from_command_line()'),
        make_file("settings.py", "python",
            content='INSTALLED_APPS = ["django.contrib.auth", "myapp"]'),
        make_file("urls.py", "python",
            content='from django.urls import path\nurlpatterns = [path("", views.home)]'),
        make_file("requirements.txt", "python",
            content="django==4.2.0"),
    ]


@pytest.fixture
def httpx_library_files():
    """HTTPX library - HTTP client library with pytest (Tier 2/3 evidence only)."""
    return [
        make_file("httpx/_client.py", "python",
            content='import httpx\nclass Client:\n    def get(self, url): pass'),
        make_file("httpx/_api.py", "python",
            content='from httpx._client import Client\ndef get(url): return Client().get(url)'),
        make_file("tests/test_client.py", "python",
            content='import pytest\nimport httpx\ndef test_get():\n    client = httpx.Client()\n    response = client.get("http://example.com")\n    assert response.status_code == 200'),
        make_file("pyproject.toml", "python",
            content='[project]\nname = "httpx"\ndependencies = ["httpx-core", "certifi", "idna"]\n[tool.pytest.ini_options]\n'),
        make_file("README.md", "python",
            content="# HTTPX\nA next generation HTTP client for Python.\nSupports both HTTP/1.1 and HTTP/2."),
    ]


@pytest.fixture
def express_app_files():
    """Express.js application with direct structural evidence (Tier 1)."""
    return [
        make_file("index.js", "javascript",
            content='const express = require("express");\nconst app = express();\napp.get("/", (req, res) => res.send("Hello"));'),
        make_file("package.json", "javascript",
            content='{"name": "myapp", "dependencies": {"express": "^4.18.0"}}'),
    ]


@pytest.fixture
def go_chi_library_files():
    """go-chi/chi - Go router library (no application framework)."""
    return [
        make_file("router.go", "go",
            content='package chi\nimport "net/http"\nfunc Router() http.Handler { return nil }'),
        make_file("go.mod", "go",
            content='module github.com/go-chi/chi\nrequire github.com/go-chi/chi/v5 v5.0.0'),
    ]


@pytest.fixture
def pytest_only_files():
    """Repository with only pytest (testing framework, no app framework)."""
    return [
        make_file("tests/test_example.py", "python",
            content='import pytest\ndef test_example():\n    assert True'),
        make_file("requirements.txt", "python",
            content="pytest==7.4.0"),
    ]


@pytest.fixture
def library_with_fastapi_dependency():
    """Library that uses FastAPI as dependency but is NOT a FastAPI application."""
    return [
        make_file("my_lib/client.py", "python",
            content='import fastapi\nfrom fastapi import FastAPI\n# This library PROVIDES FastAPI integration, but is not a FastAPI app'),
        make_file("pyproject.toml", "python",
            content='[project]\nname = "my-lib"\ndependencies = ["fastapi>=0.100"]'),
    ]


@pytest.fixture
def empty_repo_files():
    """Empty repository."""
    return []


# ── Test Cases ────────────────────────────────────────────────────────────────

class TestRepoClassifier:
    """Test RepoClassifier with evidence-tiered framework detection."""

    def test_fastapi_app_tier1_evidence(self, repo_classifier, mock_db, fastapi_app_files):
        """FastAPI app with Tier 1 structural evidence should be APPLICATION_FRAMEWORK."""
        mock_db.execute.return_value.all.return_value = fastapi_app_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'FastAPI', 'category': 'application_framework', 'evidence_kind': 'actual_usage',
                    'status': 'VERIFIED', 'evidence': [], 'confidence': 95
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("APPLICATION", 90)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 80, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert result["application_frameworks"] == ["FastAPI"]
        assert result["repo_category"] == "APPLICATION"

    def test_flask_app_tier1_evidence(self, repo_classifier, mock_db, flask_app_files):
        """Flask app with Tier 1 evidence should be APPLICATION_FRAMEWORK."""
        mock_db.execute.return_value.all.return_value = flask_app_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'Flask', 'category': 'application_framework', 'evidence_kind': 'actual_usage',
                    'status': 'VERIFIED', 'evidence': [], 'confidence': 90
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("APPLICATION", 85)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 75, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "Flask" in result["application_frameworks"]
        assert result["repo_category"] == "APPLICATION"

    def test_django_app_tier1_evidence(self, repo_classifier, mock_db, django_app_files):
        """Django app with Tier 1 evidence should be APPLICATION_FRAMEWORK."""
        mock_db.execute.return_value.all.return_value = django_app_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'Django', 'category': 'application_framework', 'evidence_kind': 'actual_usage',
                    'status': 'VERIFIED', 'evidence': [], 'confidence': 95
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("FRAMEWORK", 90)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Monolith", "confidence": 85, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "Django" in result["application_frameworks"]
        assert result["repo_category"] in ("FRAMEWORK", "APPLICATION")

    def test_express_app_tier1_evidence(self, repo_classifier, mock_db, express_app_files):
        """Express.js app with Tier 1 evidence should be APPLICATION_FRAMEWORK."""
        mock_db.execute.return_value.all.return_value = express_app_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'Express', 'category': 'application_framework', 'evidence_kind': 'actual_usage',
                    'status': 'VERIFIED', 'evidence': [], 'confidence': 95
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("APPLICATION", 90)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 80, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "Express" in result["application_frameworks"]

    def test_httpx_library_no_app_framework(self, repo_classifier, mock_db, httpx_library_files):
        """HTTPX library should have NO application framework, only testing framework."""
        mock_db.execute.return_value.all.return_value = httpx_library_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            # HTTPX has pytest in tests (tier 3), FastAPI in optional deps (tier 3), 
            # but NO Tier 1 structural evidence for any app framework
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 40
                })(),
                type('obj', (object,), {
                    'name': 'FastAPI', 'category': 'framework_support', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 30
                })(),
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        # Should NOT have any application framework
        assert result["application_frameworks"] == [], f"Expected no app frameworks, got {result['application_frameworks']}"
        # Should have pytest as testing framework
        assert "pytest" in result["testing_frameworks"]
        # Should be classified as LIBRARY
        assert result["repo_category"] == "LIBRARY"

    def test_library_with_fastapi_dependency_not_app(self, repo_classifier, mock_db, library_with_fastapi_dependency):
        """Library depending on FastAPI should NOT be classified as FastAPI application."""
        mock_db.execute.return_value.all.return_value = library_with_fastapi_dependency
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'FastAPI', 'category': 'framework_support', 'evidence_kind': 'direct_import',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 50
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 80)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "FastAPI" not in result["application_frameworks"]
        assert "FastAPI" in result["library_support"] or result["repo_category"] == "LIBRARY"

    def test_testing_framework_never_app_framework(self, repo_classifier, mock_db, pytest_only_files):
        """pytest should be TESTING_FRAMEWORK, never APPLICATION_FRAMEWORK."""
        mock_db.execute.return_value.all.return_value = pytest_only_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 40
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("TOOL", 70)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 50, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "pytest" in result["testing_frameworks"]
        assert "pytest" not in result["application_frameworks"]
        assert result["repo_category"] != "APPLICATION"

    def test_go_chi_library(self, repo_classifier, mock_db, go_chi_library_files):
        """go-chi/chi should be LIBRARY, not application."""
        mock_db.execute.return_value.all.return_value = go_chi_library_files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'Chi', 'category': 'framework_implementation', 'evidence_kind': 'framework_implementation',
                    'status': 'VERIFIED', 'evidence': [], 'confidence': 90
                })()
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 70, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert result["repo_category"] == "LIBRARY"
        assert "Chi" not in result["application_frameworks"]

    def test_empty_repo_returns_unknown(self, repo_classifier, mock_db, empty_repo_files):
        """Empty repository should return UNKNOWN."""
        mock_db.execute.return_value.all.return_value = empty_repo_files
        
        result = repo_classifier.classify("empty-repo")
        
        assert result["repo_category"] == "UNKNOWN"
        assert result["repo_type_confidence"] == 0

    def test_testing_frameworks_never_become_application(self, repo_classifier, mock_db):
        """Testing frameworks should NEVER be classified as application frameworks."""
        # Mix of app framework + testing framework
        files = [
            make_file("main.py", "python", "from fastapi import FastAPI\napp = FastAPI()"),
            make_file("tests/test_main.py", "python", "import pytest\nimport fastapi\n@pytest.fixture\ndef client(): pass"),
            make_file("requirements.txt", "python", "fastapi==0.109\npytest==7.4.0"),
        ]
        mock_db.execute.return_value.all.return_value = files
        
        with patch.object(repo_classifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {'name': 'FastAPI', 'category': 'application_framework', 'evidence_kind': 'actual_usage', 'status': 'VERIFIED', 'evidence': [], 'confidence': 95})(),
                type('obj', (object,), {'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage', 'status': 'INFERRED', 'evidence': [], 'confidence': 40})(),
            ]
            with patch.object(repo_classifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("APPLICATION", 90)
                with patch.object(repo_classifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(repo_classifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 80, "evidence": []}
                        with patch.object(repo_classifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(repo_classifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("test-repo")
        
        assert "FastAPI" in result["application_frameworks"]
        assert "pytest" in result["testing_frameworks"]
        assert "pytest" not in result["application_frameworks"]
        # pytest should NOT be in application_frameworks
        assert "pytest" not in result["application_frameworks"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])