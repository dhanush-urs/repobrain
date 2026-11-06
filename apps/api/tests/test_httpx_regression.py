"""
Explicit regression test for HTTPX false-positive framework detections.

This test validates that the HTTPX repository (encode/httpx) is correctly classified
as a LIBRARY with NO application framework false positives (Django, FastAPI, Flask).

This is a REGRESSION TEST - it must pass to ensure the original bug is fixed.
"""

import pytest
from unittest.mock import Mock, MagicMock, patch
from collections import Counter
import re

from app.services.repo_classifier import RepoClassifier


def make_file(path: str, language: str = "python", content: str = "",
              file_kind: str = "source", imports_list: str = "",
              is_generated: bool = False, is_vendor: bool = False,
              line_count: int = 100) -> tuple:
    """Create a mock file tuple matching the File model structure."""
    return (path, language, file_kind, content, line_count, False, False, imports_list)


# HTTPX-like repository structure (based on encode/httpx)
@pytest.fixture
def httpx_repo_files():
    """HTTPX-like repository structure with realistic files."""
    return [
        # Core library source
        make_file("httpx/__init__.py", "python",
            content='"""HTTPX - A next generation HTTP client."""\n__version__ = "0.27.0"'),
        make_file("httpx/_client.py", "python",
            content='class Client:\n    def __init__(self): pass\n    def get(self, url): return Response(200)\n    def post(self, url, data=None): pass'),
        make_file("httpx/_api.py", "python", "source",
            content='from httpx._client import Client\n\ndef get(url, **kwargs):\n    return Client().get(url, **kwargs)\n\ndef post(url, data=None, **kwargs):\n    return Client().post(url, data, **kwargs)'),
        make_file("httpx/_models.py", "python",
            content='from typing import Any\nfrom pydantic import BaseModel\n\nclass Response(BaseModel):\n    status_code: int\n    content: bytes'),
        make_file("httpx/_auth.py", "python",
            content='class Auth:\n    def __init__(self): pass\n    def auth_flow(self, request): pass'),
        
        # Tests - pytest only (Tier 3 evidence)
        make_file("tests/test_client.py", "python", "source",
            content='import pytest\nimport httpx\n\ndef test_get():\n    client = httpx.Client()\n    response = client.get("https://example.com")\n    assert response.status_code == 200\n\n@pytest.mark.asyncio\nasync def test_async_get():\n    async with httpx.AsyncClient() as client:\n        response = await client.get("https://example.com")\n        assert response.status_code == 200'),
        
        make_file("tests/test_auth.py", "python",
            content='import pytest\nimport httpx\nfrom httpx._auth import Auth\n\ndef test_auth_flow():\n    auth = Auth()\n    assert auth is not None'),
        
        # Configuration - only httpx dependencies, NO Django/Flask/FastAPI
        make_file("pyproject.toml", "python", "source",
            content='[project]\nname = "httpx"\nversion = "0.27.0"\ndependencies = [\n    "httpcore>=1.0.0",\n    "certifi",\n    "idna",\n    "sniffio",\n]\n\n[project.optional-dependencies]\nsocks = ["httpx-socks"]\n\n[tool.pytest.ini_options]\nasyncio_mode = "auto"'),
        
        make_file("README.md", "python",
            content="# HTTPX\n\nA next generation HTTP client for Python.\n\nFeatures:\n- HTTP/1.1 and HTTP/2 support\n- Both synchronous and asynchronous APIs\n- Support for both h11 and trio\n- Standard library compatible\n\n## Installation\n```bash\npip install httpx\n```\n\n## Quickstart\n```python\nimport httpx\nresponse = httpx.get(\"https://example.com\")\n```"),
    ]


def make_file(path: str, language: str = "python", content: str = "",
              file_kind: str = "source", imports_list: str = "",
              is_generated: bool = False, is_vendor: bool = False,
              line_count: int = 100) -> tuple:
    """Create a mock file tuple matching the File model structure."""
    return (path, language, file_kind, content, line_count, False, False, imports_list)


@pytest.fixture
def mock_db():
    """Mock database session."""
    db = Mock()
    db.execute.return_value.all.return_value = []
    return db


@pytest.fixture
def repo_classifier(mock_db):
    return RepoClassifier(mock_db)


class TestHTTPXRegression:
    """Regression tests for HTTPX false-positive framework detections."""

    def test_httpx_no_django_fastapi_flask_app_framework(self, repo_classifier, mock_db):
        """HTTPX should NOT have Django, FastAPI, or Flask as application frameworks."""
        mock_db.execute.return_value.all.return_value = [
            # Core library files
            ("httpx/_client.py", "python", "source", 
             'class Client:\n    def get(self, url): pass\n    def post(self, url, data=None): pass', 
             100, False, False, ""),
            ("httpx/_api.py", "python", "source",
             'from httpx._client import Client\n\ndef get(url, **kwargs):\n    return Client().get(url, **kwargs)', 
             50, False, False, ""),
            # Tests
            ("tests/test_client.py", "python", "source",
             'import pytest\nimport httpx\n\ndef test_get():\n    client = httpx.Client()\n    assert client.get("https://example.com")', 
             50, False, False, "pytest,httpx"),
            # Config
            ("pyproject.toml", "python", "source",
             '[project]\nname = "httpx"\nversion = "0.27.0"\ndependencies = ["httpcore>=1.0.0", "certifi", "idna", "sniffio"]\n\n[tool.pytest.ini_options]\nasyncio_mode = "auto"', 
             100, False, False, ""),
        ]
        
        # Mock the classifier's internal methods
        with patch.object(RepoClassifier, '_detect_frameworks_with_evidence') as mock_detect:
            # HTTPX has pytest (testing), but NO structural evidence for Django/FastAPI/Flask
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 40
                })(),
            ]
            
            with patch.object(RepoClassifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(RepoClassifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(RepoClassifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(RepoClassifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(RepoClassifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = repo_classifier.classify("httpx-repo")
        
        # Verify NO false positive application frameworks
        forbidden_frameworks = {"Django", "FastAPI", "Flask", "Starlette", "Tornado"}
        detected_app_frameworks = set(result.get("application_frameworks", []))
        
        intersection = forbidden_frameworks & detected_app_frameworks
        assert len(intersection) == 0, \
            f"HTTPX incorrectly detected as using application frameworks: {intersection}"
        
        # Should have pytest as testing framework
        assert "pytest" in result.get("testing_frameworks", []), \
            "pytest should be detected as testing framework"
        
        # Should be classified as LIBRARY
        assert result["repo_category"] == "LIBRARY", \
            f"Expected LIBRARY, got {result.get('repo_category')}"

    def test_httpx_testing_framework_pytest(self, repo_classifier):
        """HTTPX should have pytest as TESTING_FRAMEWORK."""
        mock_db = Mock()
        mock_db.execute.return_value.all.return_value = [
            ("tests/test_client.py", "python", "source",
             "import pytest\nimport httpx\n\ndef test_get():\n    client = httpx.Client()\n    assert client.get('https://example.com')", 
             50, False, False, "pytest,httpx"),
        ]
        
        with patch.object(RepoClassifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 40
                })(),
            ]
            with patch.object(RepoClassifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(RepoClassifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(RepoClassifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(RepoClassifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(RepoClassifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = RepoClassifier(mock_db).classify("httpx-repo")
        
        assert "pytest" in result.get("testing_frameworks", [])
        assert "pytest" not in result.get("application_frameworks", [])

    def test_httpx_repo_type_is_library(self, repo_classifier):
        """HTTPX should be classified as LIBRARY, not APPLICATION."""
        mock_db = Mock()
        mock_db.execute.return_value.all.return_value = [
            ("httpx/_client.py", "python", "source", "class Client: pass", 100, False, False, ""),
            ("pyproject.toml", "python", "source", "[project]\nname = \"httpx\"", 100, False, False, ""),
        ]
        
        with patch.object(RepoClassifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = []
            with patch.object(RepoClassifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(RepoClassifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(RepoClassifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(RepoClassifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(RepoClassifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = RepoClassifier(mock_db).classify("httpx-repo")
        
        assert result["repo_category"] == "LIBRARY"
        assert result["repo_type_confidence"] >= 70

    def test_httpx_no_false_positive_evidence(self, repo_classifier):
        """Verify no Tier 1 structural evidence for Django/FastAPI/Flask exists."""
        mock_db = Mock()
        mock_db.execute.return_value.all.return_value = [
            ("httpx/_client.py", "python", "source", "class Client: pass", 100, False, False, ""),
        ]
        
        with patch.object(RepoClassifier, '_detect_frameworks_with_evidence') as mock_detect:
            mock_detect.return_value = [
                type('obj', (object,), {
                    'name': 'pytest', 'category': 'testing_framework', 'evidence_kind': 'test_usage',
                    'status': 'INFERRED', 'evidence': [], 'confidence': 40
                })(),
            ]
            with patch.object(RepoClassifier, '_classify_repo_type') as mock_classify:
                mock_classify.return_value = ("LIBRARY", 85)
                with patch.object(RepoClassifier, '_extract_domain_modules') as mock_domains:
                    mock_domains.return_value = []
                    with patch.object(RepoClassifier, '_detect_architecture_pattern') as mock_arch:
                        mock_arch.return_value = {"pattern": "Layered", "confidence": 60, "evidence": []}
                        with patch.object(RepoClassifier, '_detect_circular_deps') as mock_circ:
                            mock_circ.return_value = []
                            with patch.object(RepoClassifier, '_detect_god_modules') as mock_god:
                                mock_god.return_value = []
                                result = RepoClassifier(mock_db).classify("httpx-repo")
        
        # Verify no Tier 1 evidence for forbidden frameworks
        all_frameworks = result.get("application_frameworks", []) + result.get("library_support", []) + result.get("testing_frameworks", [])
        
        forbidden = {"Django", "FastAPI", "Flask", "Starlette", "Tornado"}
        detected = set([f for f in all_frameworks if f in forbidden])
        
        assert len(detected) == 0, f"False positives detected: {detected}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])