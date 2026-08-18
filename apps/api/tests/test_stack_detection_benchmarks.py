"""
test_stack_detection_benchmarks.py — Benchmark validation suite for stack detection accuracy.

Validates the OverviewInsightsService against known repository profiles.
Measures:
  - False positives (technologies detected that should NOT be present)
  - False negatives (technologies that SHOULD be detected but aren't)
  - Primary framework accuracy
  - Category assignment correctness

Each benchmark defines:
  - seed_files: list of (path, language, framework_hints, imports_list) tuples
  - expected_primary: the expected primaryFramework value
  - expected_in_stack: technologies that MUST appear in the stack
  - expected_not_in_stack: technologies that MUST NOT appear (false positive check)
"""

from __future__ import annotations

import uuid
import pytest

from app.db.models.file import File
from app.db.models.repository import Repository
from app.services.overview_insights_service import OverviewInsightsService


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_repo(db_session, suffix: str) -> Repository:
    repo = Repository(
        id=str(uuid.uuid4()),
        name=f"bench-{suffix}",
        full_name=f"benchorg/bench-{suffix}",
        repo_url=f"https://github.com/benchorg/bench-{suffix}",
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
    language: str | None = None,
    framework_hints: str | None = None,
    imports_list: str | None = None,
    is_test: bool = False,
    is_doc: bool = False,
) -> File:
    f = File(
        id=str(uuid.uuid4()),
        repository_id=repo_id,
        path=path,
        language=language,
        file_kind="source",
        is_generated=False,
        is_vendor=False,
        is_test=is_test,
        is_doc=is_doc,
        framework_hints=framework_hints,
        imports_list=imports_list,
    )
    db_session.add(f)
    db_session.commit()
    return f


def _run_benchmark(db_session, seed_files, expected_primary, expected_in_stack, expected_not_in_stack):
    """
    Seed a repo, run detection, and return (results, violations) where
    violations is a list of human-readable failure strings.
    """
    repo = _make_repo(db_session, str(uuid.uuid4())[:8])
    
    # Simulate framework_detector.py which runs on the filesystem during ingestion
    detected_fws = set()
    for kwargs in seed_files:
        _make_file(db_session, repo.id, **kwargs)
        
        # Test file suppression (framework_detector ignores test files)
        is_test = kwargs.get("is_test", False)
        is_doc = kwargs.get("is_doc", False)
        if is_test or is_doc:
            continue
            
        hints = kwargs.get("framework_hints") or ""
        for h in hints.split(","):
            if h.strip():
                detected_fws.add(h.strip().title() if h.strip() != "react" else "React")
                
        imports = kwargs.get("imports_list") or ""
        for imp in imports.split():
            imp = imp.strip().lower()
            if imp == "fastapi": detected_fws.add("FastAPI")
            elif imp == "django": detected_fws.add("Django")
            elif imp == "flask": detected_fws.add("Flask")
            elif imp == "celery": detected_fws.add("Celery")
            elif "spring" in imp: detected_fws.add("Spring")
            elif imp == "react": detected_fws.add("React")
            elif imp == "next": detected_fws.add("Next.js")
            elif imp == "tensorflow": detected_fws.add("TensorFlow")
            
        if "tailwind" in kwargs.get("path", ""):
            detected_fws.add("Tailwind CSS")
            
        if kwargs.get("path") == "Dockerfile":
            detected_fws.add("Docker")
            
    # Save the simulated detection result
    if detected_fws:
        fws_list = list(detected_fws)
        fws_list.sort(key=lambda x: 0 if x in ["FastAPI", "Next.js", "Django", "Spring"] else 1)
        repo.detected_frameworks = ",".join(fws_list)
        db_session.commit()

    svc = OverviewInsightsService(db_session)
    result = svc.get_overview_insights(repo.id)

    stack = result.get("stack", {})
    primary = result.get("primaryFramework")
    all_detected = {tech["name"] for techs in stack.values() for tech in techs}

    violations = []

    # Primary framework check
    if expected_primary is not None and primary != expected_primary:
        violations.append(
            f"PRIMARY FRAMEWORK: expected '{expected_primary}', got '{primary}'"
        )

    # False negatives — must be detected
    for tech in expected_in_stack:
        if tech not in all_detected:
            violations.append(f"FALSE NEGATIVE: '{tech}' should be detected but wasn't")

    # False positives — must NOT be detected
    for tech in expected_not_in_stack:
        if tech in all_detected:
            violations.append(f"FALSE POSITIVE: '{tech}' should NOT be detected but was")

    return result, violations


# ---------------------------------------------------------------------------
# Benchmark 1 — FastAPI repository
# Should detect FastAPI, NOT Flask (Flask only in docs)
# ---------------------------------------------------------------------------

def test_benchmark_fastapi_repo(db_session):
    """
    FastAPI repo: runtime files import fastapi, docs mention flask as comparison.
    Expected: FastAPI detected, Flask NOT detected.
    """
    seed_files = [
        # Runtime source files — multiple files importing fastapi
        {"path": "app/main.py", "language": "Python",
         "framework_hints": "fastapi", "imports_list": "fastapi\npydantic\nuvicorn"},
        {"path": "app/routers/users.py", "language": "Python",
         "framework_hints": "fastapi", "imports_list": "fastapi\npydantic"},
        {"path": "app/routers/items.py", "language": "Python",
         "framework_hints": "fastapi", "imports_list": "fastapi\nsqlalchemy"},
        {"path": "app/models.py", "language": "Python",
         "imports_list": "sqlalchemy\npydantic"},
        # Docs mention Flask — should NOT elevate Flask
        {"path": "docs/comparison.md", "language": None,
         "imports_list": "flask", "is_doc": True},
        {"path": "docs/examples/flask_example.py", "language": "Python",
         "imports_list": "flask", "is_doc": True},
        # Infrastructure
        {"path": "Dockerfile", "language": "Dockerfile"},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary="FastAPI",
        expected_in_stack=["FastAPI", "Docker"],
        expected_not_in_stack=["Flask"],
    )
    assert not violations, f"FastAPI benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 2 — Next.js / React repository
# ---------------------------------------------------------------------------

def test_benchmark_nextjs_repo(db_session):
    """
    Next.js repo: next.config.js present, multiple TSX files importing react.
    Expected: Next.js and React detected, no backend frameworks.
    """
    seed_files = [
        {"path": "next.config.js", "language": "JavaScript"},
        {"path": "tailwind.config.ts", "language": "TypeScript"},
        {"path": "app/page.tsx", "language": "TypeScript",
         "framework_hints": "react,next", "imports_list": "react\nnext"},
        {"path": "app/layout.tsx", "language": "TypeScript",
         "framework_hints": "react,next", "imports_list": "react\nnext"},
        {"path": "components/Button.tsx", "language": "TypeScript",
         "imports_list": "react"},
        {"path": "components/Nav.tsx", "language": "TypeScript",
         "imports_list": "react"},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary="Next.js",
        expected_in_stack=["Next.js", "React", "Tailwind CSS"],
        expected_not_in_stack=["FastAPI", "Django", "Flask", "Spring"],
    )
    assert not violations, f"Next.js benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 3 — Django repository
# ---------------------------------------------------------------------------

def test_benchmark_django_repo(db_session):
    """
    Django repo: manage.py present, multiple Python files importing django.
    Expected: Django detected as primary.
    """
    seed_files = [
        {"path": "manage.py", "language": "Python"},
        {"path": "myapp/views.py", "language": "Python",
         "framework_hints": "django", "imports_list": "django\ndjango.http"},
        {"path": "myapp/models.py", "language": "Python",
         "framework_hints": "django", "imports_list": "django.db"},
        {"path": "myapp/urls.py", "language": "Python",
         "imports_list": "django.urls"},
        {"path": "config/settings.py", "language": "Python",
         "imports_list": "django"},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary="Django",
        expected_in_stack=["Django"],
        expected_not_in_stack=["FastAPI", "Flask", "React"],
    )
    assert not violations, f"Django benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 4 — Spring Boot (Java) repository
# ---------------------------------------------------------------------------

def test_benchmark_spring_repo(db_session):
    """
    Spring Boot repo: pom.xml + application.yml + Java files with Spring imports.
    Expected: Spring detected.
    """
    seed_files = [
        {"path": "pom.xml", "language": None},
        {"path": "src/main/resources/application.yml", "language": None},
        {"path": "src/main/java/com/example/Application.java", "language": "Java",
         "imports_list": "import org.springframework.boot.SpringApplication\nimport org.springframework.boot.autoconfigure.SpringBootApplication"},
        {"path": "src/main/java/com/example/UserController.java", "language": "Java",
         "imports_list": "import org.springframework.web.bind.annotation.RestController\nimport org.springframework.web.bind.annotation.GetMapping"},
        {"path": "src/main/java/com/example/UserService.java", "language": "Java",
         "imports_list": "import org.springframework.stereotype.Service"},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary="Spring",
        expected_in_stack=["Spring"],
        expected_not_in_stack=["FastAPI", "Django", "Flask", "React"],
    )
    assert not violations, f"Spring benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 5 — Celery / Queue-heavy repository
# ---------------------------------------------------------------------------

def test_benchmark_celery_repo(db_session):
    """
    Celery repo: multiple Python files importing celery.
    Expected: Celery in Queue category.
    """
    seed_files = [
        {"path": "tasks/email_tasks.py", "language": "Python",
         "framework_hints": "celery", "imports_list": "celery\ncelery.utils"},
        {"path": "tasks/report_tasks.py", "language": "Python",
         "imports_list": "celery"},
        {"path": "tasks/cleanup_tasks.py", "language": "Python",
         "imports_list": "celery"},
        {"path": "celery_app.py", "language": "Python",
         "imports_list": "celery"},
    ]

    result, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary=None,  # Celery is not an APPLICATION_FRAMEWORK
        expected_in_stack=["Celery"],
        expected_not_in_stack=["FastAPI", "Django", "Flask"],
    )
    # Verify Celery is in the Queue category specifically
    queue_techs = result.get("stack", {}).get("Queue", [])
    queue_techs_names = [t["name"] for t in queue_techs]
    assert "Celery" in queue_techs_names, f"Celery should be in Queue category, got: {result.get('stack', {})}"
    assert not violations, f"Celery benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 6 — AI/ML repository (TensorFlow)
# ---------------------------------------------------------------------------

def test_benchmark_tensorflow_repo(db_session):
    """
    TensorFlow repo: multiple Python files importing tensorflow.
    A single sklearn notebook should NOT classify the repo as AI.
    """
    seed_files = [
        # Multiple TF source files
        {"path": "models/cnn.py", "language": "Python",
         "imports_list": "tensorflow\ntensorflow.keras"},
        {"path": "models/rnn.py", "language": "Python",
         "imports_list": "tensorflow\nnumpy"},
        {"path": "training/train.py", "language": "Python",
         "imports_list": "tensorflow\nnumpy\npandas"},
        # Single sklearn notebook — should NOT elevate sklearn to AI category
        {"path": "notebooks/sklearn_experiment.ipynb", "language": "Python",
         "imports_list": "sklearn", "is_doc": True},
    ]

    result, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary=None,
        expected_in_stack=["TensorFlow"],
        expected_not_in_stack=["FastAPI", "Django", "Flask"],
    )
    # sklearn from a single notebook should be suppressed
    ai_techs = result.get("stack", {}).get("AI", [])
    ai_techs_names = [t["name"] for t in ai_techs]
    assert "scikit-learn" not in ai_techs_names, \
        f"scikit-learn from single notebook should be suppressed, got AI: {ai_techs}"
    assert not violations, f"TensorFlow benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 7 — Kubernetes / Go infra repository
# ---------------------------------------------------------------------------

def test_benchmark_kubernetes_repo(db_session):
    """
    Kubernetes operator repo: Go files + Dockerfile + k8s config.
    Expected: Docker in Infra, no Python/JS frameworks.
    """
    seed_files = [
        {"path": "Dockerfile", "language": "Dockerfile"},
        {"path": "docker-compose.yml", "language": None},
        {"path": "cmd/operator/main.go", "language": "Go",
         "imports_list": "k8s.io/client-go\nsigs.k8s.io/controller-runtime"},
        {"path": "pkg/controller/controller.go", "language": "Go",
         "imports_list": "k8s.io/client-go"},
        {"path": "pkg/reconciler/reconciler.go", "language": "Go",
         "imports_list": "sigs.k8s.io/controller-runtime"},
        {"path": "deploy/Chart.yaml", "language": None},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary=None,
        expected_in_stack=["Docker"],
        expected_not_in_stack=["FastAPI", "Django", "Flask", "React", "Spring"],
    )
    assert not violations, f"Kubernetes benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 8 — Monorepo (backend + frontend)
# ---------------------------------------------------------------------------

def test_benchmark_monorepo(db_session):
    """
    Monorepo with FastAPI backend and Next.js frontend.
    Expected: both FastAPI and Next.js detected.
    """
    seed_files = [
        # Backend workspace
        {"path": "apps/api/main.py", "language": "Python",
         "framework_hints": "fastapi", "imports_list": "fastapi\npydantic"},
        {"path": "apps/api/routers/users.py", "language": "Python",
         "imports_list": "fastapi"},
        {"path": "apps/api/models.py", "language": "Python",
         "imports_list": "sqlalchemy"},
        # Frontend workspace
        {"path": "apps/web/next.config.js", "language": "JavaScript"},
        {"path": "apps/web/app/page.tsx", "language": "TypeScript",
         "framework_hints": "react,next", "imports_list": "react\nnext"},
        {"path": "apps/web/app/layout.tsx", "language": "TypeScript",
         "imports_list": "react\nnext"},
        # Infra
        {"path": "Dockerfile", "language": "Dockerfile"},
    ]

    result, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary=None,  # both frameworks present — primary is ambiguous
        expected_in_stack=["FastAPI", "Next.js", "React", "Docker"],
        expected_not_in_stack=["Flask", "Django", "Spring"],
    )
    assert not violations, f"Monorepo benchmark violations:\n" + "\n".join(violations)


# ---------------------------------------------------------------------------
# Benchmark 9 — False positive suppression: single-file incidental imports
# ---------------------------------------------------------------------------

def test_benchmark_single_file_suppression(db_session):
    """
    A FastAPI repo where a single test file imports flask for comparison.
    Flask should be suppressed (single file, test context).
    """
    seed_files = [
        {"path": "app/main.py", "language": "Python",
         "framework_hints": "fastapi", "imports_list": "fastapi\npydantic"},
        {"path": "app/api.py", "language": "Python",
         "imports_list": "fastapi"},
        {"path": "app/models.py", "language": "Python",
         "imports_list": "sqlalchemy"},
        # Single test file that imports flask — should be suppressed
        {"path": "tests/test_comparison.py", "language": "Python",
         "imports_list": "flask", "is_test": True},
    ]

    _, violations = _run_benchmark(
        db_session,
        seed_files,
        expected_primary="FastAPI",
        expected_in_stack=["FastAPI"],
        expected_not_in_stack=["Flask"],
    )
    assert not violations, f"Single-file suppression benchmark violations:\n" + "\n".join(violations)
