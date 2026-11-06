import os
from collections.abc import Generator
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

# Force test-safe env BEFORE importing app settings
os.environ["APP_ENV"] = "test"
# Use in-memory SQLite for tests to avoid index conflicts and ensure clean state
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from app.api.deps import get_db
from app.db.base import Base
from app.db.session import engine, SessionLocal as TestingSessionLocal
from app.main import app


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function", autouse=True)
def setup_test_db():
    """Ensure clean state for each test by dropping and creating all tables."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    app.dependency_overrides[get_db] = override_get_db

    yield

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(scope="function")
def db_session() -> Generator[Session, None, None]:
    """Provide a database session for tests."""
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="function")
def client() -> Generator[TestClient, None, None]:
    """Provide a test client for tests."""
    with TestClient(app) as c:
        yield c


# ── Repository Fixtures for Phase 4J.7 ──────────────────────────────────────

def _make_file(path: str, language: str = "python", content: str = "",
               file_kind: str = "source", imports_list: str = "",
               is_generated: bool = False, is_vendor: bool = False,
               line_count: int = 100) -> tuple:
    """Create a mock file tuple matching the File model structure."""
    return (path, language, file_kind, content, line_count, False, False, imports_list)


@pytest.fixture
def httpx_repo_files():
    """HTTPX - HTTP client library (LIBRARY, pytest testing)."""
    return [
        _make_file("httpx/_client.py", "python", "source",
                   'class Client: pass', 100, False, False, ""),
        _make_file("httpx/_api.py", "python", "source",
                   'from httpx._client import Client\n\ndef get(url, **kwargs):\n    return Client().get(url, **kwargs)', 
                   50, False, False, ""),
        _make_file("tests/test_client.py", "python", "source",
                   "import pytest\nimport httpx\n\ndef test_get():\n    client = httpx.Client()", 
                   50, False, False, "pytest"),
        _make_file("pyproject.toml", "python",
                   '[project]\nname = "httpx"\ndependencies = ["httpcore", "certifi", "idna", "sniffio"]\n\n[tool.pytest.ini_options]\nasyncio_mode = "auto"', 
                   100, False, False, ""),
    ]


@pytest.fixture
def fastapi_repo_files():
    """FastAPI - Modern Python web framework (FRAMEWORK)."""
    return [
        _make_file("fastapi/__init__.py", "python", "source",
                   'from fastapi import FastAPI\n__version__ = "0.109.0"', 100, False, False, ""),
        _make_file("fastapi/applications.py", "python", "source",
                   'class FastAPI:\n    def __init__(self): pass\n    def get(self, path): pass', 100, False, False, ""),
        _make_file("fastapi/routing.py", "python", "source",
                   'class APIRouter:\n    def get(self, path): pass', 100, False, False, ""),
        _make_file("tests/test_app.py", "python", "source",
                   "import pytest\nfrom fastapi import FastAPI\nfrom fastapi.testclient import TestClient\n\ndef test_app():\n    app = FastAPI()\n    client = TestClient(app)", 50, False, False, "pytest"),
        _make_file("pyproject.toml", "python",
                   '[project]\nname = "fastapi"\ndependencies = ["starlette", "pydantic", "typing-extensions"]\n\n[project.optional-dependencies]\ntest = ["pytest", "httpx"]', 100, False, False, ""),
    ]


@pytest.fixture
def flask_repo_files():
    """Flask - Python microframework (FRAMEWORK)."""
    return [
        _make_file("flask/__init__.py", "python", "source",
                   'from flask import Flask\n__version__ = "2.3.0"', 100, False, False, ""),
        _make_file("flask/app.py", "python", "source",
                   'class Flask:\n    def route(self, rule): pass\n    def run(self): pass', 100, False, False, ""),
        _make_file("tests/test_app.py", "python", "source",
                   "import pytest\nfrom flask import Flask\n\ndef test_app():\n    app = Flask(__name__)\n    assert app", 50, False, False, "pytest"),
        _make_file("setup.py", "python",
                   'from setuptools import setup\nsetup(name="Flask", install_requires=["werkzeug", "jinja2"])', 100, False, False, ""),
    ]


@pytest.fixture
def django_repo_files():
    """Django - Python web framework (FRAMEWORK)."""
    return [
        _make_file("django/__init__.py", "python", "source",
                   'from django.conf import settings\n__version__ = "4.2.0"', 100, False, False, ""),
        _make_file("django/conf/__init__.py", "python", "source",
                   'from django.conf import Settings', 100, False, False, ""),
        _make_file("django/db/models.py", "python", "source",
                   'class Model:\n    class Meta: pass', 100, False, False, ""),
        _make_file("manage.py", "python", "source",
                   'from django.core.management import execute_from_command_line', 50, False, False, ""),
        _make_file("requirements.txt", "python", "Django>=4.2,<5.0", 100, False, False, ""),
    ]


@pytest.fixture
def express_repo_files():
    """Express.js - Node.js web framework (APPLICATION)."""
    return [
        _make_file("index.js", "javascript", "source",
                   'const express = require("express");\nconst app = express();\napp.get("/", (req, res) => res.send("Hello"));', 100, False, False, ""),
        _make_file("package.json", "javascript",
                   '{"name": "express-app", "dependencies": {"express": "^4.18.0"}}', 100, False, False, ""),
    ]


@pytest.fixture
def gson_repo_files():
    """Google Gson - Java JSON library (LIBRARY)."""
    return [
        _make_file("gson/src/main/java/com/google/gson/Gson.java", "java", "source",
                   'package com.google.gson;\npublic class Gson { public String toJson(Object src) { return ""; } }', 100, False, False, ""),
        _make_file("pom.xml", "xml",
                   '<project>\n  <groupId>com.google.code.gson</groupId>\n  <artifactId>gson</artifactId>\n</project>', 100, False, False, ""),
    ]


@pytest.fixture
def go_chi_repo_files():
    """go-chi/chi - Go HTTP router library (LIBRARY)."""
    return [
        _make_file("router.go", "go", "source",
                   'package chi\nimport "net/http"\nfunc Router() http.Handler { return nil }', 100, False, False, ""),
        _make_file("go.mod", "go",
                   'module github.com/go-chi/chi/v5\n\nrequire github.com/go-chi/chi/v5 v5.0.0', 100, False, False, ""),
    ]


@pytest.fixture
def go_fx_repo_files():
    """uber-go/fx - Go dependency injection framework (LIBRARY/FRAMEWORK)."""
    return [
        _make_file("fx.go", "go", "source",
                   'package fx\nimport "context"\nfunc Provide(constructor interface{}) Option { return nil }', 100, False, False, ""),
        _make_file("go.mod", "go",
                   'module go.uber.org/fx\n\nrequire (\n  github.com/google/uuid v1.3.0\n)', 100, False, False, ""),
    ]


@pytest.fixture
def redis_repo_files():
    """Redis - C in-memory data store (SERVICE)."""
    return [
        _make_file("src/server.c", "c", "source",
                   '#include "server.h"\nint main() { return 0; }', 100, False, False, ""),
        _make_file("src/networking.c", "c", "source",
                   'void acceptTcpHandler() { }', 100, False, False, ""),
        _make_file("Makefile", "makefile",
                   'CC=gcc\nCFLAGS=-O2\nall: redis-server', 100, False, False, ""),
    ]


@pytest.fixture
def playwright_repo_files():
    """Microsoft Playwright - TypeScript browser automation (TOOL/APPLICATION)."""
    return [
        _make_file("packages/playwright-core/src/client/playwright.ts", "typescript", "source",
                   'export class Playwright { async chromium() { return null; } }', 100, False, False, ""),
        _make_file("package.json", "json",
                   '{"name": "@playwright/test", "dependencies": {"playwright-core": "*"}}', 100, False, False, ""),
    ]
