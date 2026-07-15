"""
technology_detector.py — Deterministic technology detection with confidence.

Priority order:
1. go.mod
2. Cargo.toml
3. pom.xml
4. build.gradle
5. composer.json
6. package.json
7. pyproject.toml
8. requirements.txt
9. Dockerfiles
10. lockfiles

Never infers languages from random files. Returns confidence scores.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from collections import Counter
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository

logger = __import__("logging").getLogger(__name__)


class Technology(NamedTuple):
    """A detected technology with confidence score."""
    name: str
    confidence: float
    source: str


# Priority-ordered manifest files
_MANIFEST_PRIORITY = [
    "go.mod",
    "Cargo.toml",
    "pom.xml",
    "build.gradle",
    "composer.json",
    "package.json",
    "pyproject.toml",
    "requirements.txt",
]


# Technology mappings per manifest type
_GO_MOD_TECHNOLOGIES = {
    "github.com/gin-gonic/gin": ("Gin", 0.95),
    "github.com/gofiber/fiber": ("Fiber", 0.95),
    "github.com/labstack/echo": ("Echo", 0.95),
    "github.com/go-chi/chi": ("Chi", 0.95),
    "net/http": ("Go net/http", 0.90),
    "gorm.io/gorm": ("GORM", 0.85),
    "github.com/lib/pq": ("PostgreSQL", 0.80),
    "github.com/mattn/go-sqlite3": ("SQLite", 0.80),
    "github.com/go-redis/redis": ("Redis", 0.80),
}


_CARGO_TECHNOLOGIES = {
    "actix-web": ("Actix Web", 0.95),
    "axum": ("Axum", 0.95),
    "rocket": ("Rocket", 0.95),
    "warp": ("Warp", 0.95),
    "tokio": ("Tokio", 0.85),
    "sqlx": ("SQLx", 0.85),
    "diesel": ("Diesel", 0.85),
    "serde": ("Serde", 0.80),
}


_POM_TECHNOLOGIES = {
    "spring-boot-starter": ("Spring Boot", 0.95),
    "spring-framework": ("Spring", 0.90),
    "quarkus": ("Quarkus", 0.95),
    "micronaut": ("Micronaut", 0.95),
    "jakarta": ("Jakarta EE", 0.90),
    "hibernate": ("Hibernate", 0.85),
    "junit": ("JUnit", 0.80),
}


_GRADLE_TECHNOLOGIES = {
    "org.springframework.boot": ("Spring Boot", 0.95),
    "io.quarkus": ("Quarkus", 0.95),
    "io.micronaut": ("Micronaut", 0.95),
}


_COMPOSER_TECHNOLOGIES = {
    "laravel/framework": ("Laravel", 0.95),
    "symfony/symfony": ("Symfony", 0.95),
    "slim/slim": ("Slim", 0.90),
    "laravel/lumen": ("Lumen", 0.90),
    "yiisoft/yii2": ("Yii", 0.90),
    "codeigniter/framework": ("CodeIgniter", 0.90),
    "cakephp/cakephp": ("CakePHP", 0.90),
}


_PACKAGE_JSON_TECHNOLOGIES = {
    "express": ("Express", 0.95),
    "fastify": ("Fastify", 0.95),
    "koa": ("Koa", 0.95),
    "@nestjs/core": ("NestJS", 0.95),
    "nestjs": ("NestJS", 0.95),
    "hapi": ("Hapi", 0.90),
    "hono": ("Hono", 0.90),
    "elysia": ("Elysia", 0.90),
    "react": ("React", 0.90),
    "next": ("Next.js", 0.95),
    "nextjs": ("Next.js", 0.95),
    "vue": ("Vue.js", 0.90),
    "nuxt": ("Nuxt.js", 0.95),
    "angular": ("Angular", 0.90),
    "svelte": ("Svelte", 0.90),
    "sveltekit": ("SvelteKit", 0.95),
}


_PYPROJECT_TECHNOLOGIES = {
    "fastapi": ("FastAPI", 0.95),
    "django": ("Django", 0.95),
    "flask": ("Flask", 0.95),
    "tornado": ("Tornado", 0.90),
    "sanic": ("Sanic", 0.90),
    "aiohttp": ("aiohttp", 0.90),
    "starlette": ("Starlette", 0.85),
    "falcon": ("Falcon", 0.85),
    "sqlalchemy": ("SQLAlchemy", 0.85),
    "pydantic": ("Pydantic", 0.85),
    "alembic": ("Alembic", 0.80),
}


_REQUIREMENTS_TECHNOLOGIES = {
    "fastapi": ("FastAPI", 0.95),
    "django": ("Django", 0.95),
    "flask": ("Flask", 0.95),
    "tornado": ("Tornado", 0.90),
    "sanic": ("Sanic", 0.90),
    "aiohttp": ("aiohttp", 0.90),
    "starlette": ("Starlette", 0.85),
    "falcon": ("Falcon", 0.85),
    "sqlalchemy": ("SQLAlchemy", 0.85),
    "pydantic": ("Pydantic", 0.85),
    "alembic": ("Alembic", 0.80),
}


_DOCKERFILE_TECHNOLOGIES = {
    "FROM golang": ("Go", 0.70),
    "FROM rust": ("Rust", 0.70),
    "FROM python": ("Python", 0.70),
    "FROM node": ("Node.js", 0.70),
    "FROM openjdk": ("Java", 0.70),
    "FROM eclipse-temurin": ("Java", 0.70),
    "FROM maven": ("Java", 0.70),
    "FROM gradle": ("Java", 0.70),
    "FROM composer": ("PHP", 0.70),
    "FROM ruby": ("Ruby", 0.70),
}


def _scan_files(repo_root: Path) -> list[Path]:
    """Scan repository for manifest files, excluding noise directories."""
    _, files = scan_repository(repo_root, max_depth=6, include_dirs=False, include_files=True)
    return files


def _extract_from_go_mod(content: str) -> list[Technology]:
    """Extract technologies from go.mod with confidence."""
    technologies = []
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("module"):
            continue
        for pattern, (tech, conf) in _GO_MOD_TECHNOLOGIES.items():
            if pattern in line:
                technologies.append(Technology(tech, conf, "go.mod"))
                break
    return technologies


def _extract_from_cargo_toml(content: str) -> list[Technology]:
    """Extract technologies from Cargo.toml with confidence."""
    technologies = []
    in_deps = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped in ('[dependencies]', '[dev-dependencies]'):
            in_deps = True
            continue
        if stripped.startswith('[') and in_deps:
            in_deps = False
        if in_deps and '=' in stripped:
            pkg = stripped.split('=')[0].strip().strip('"').lower()
            for pattern, (tech, conf) in _CARGO_TECHNOLOGIES.items():
                if pattern in pkg:
                    technologies.append(Technology(tech, conf, "Cargo.toml"))
                    break
    return technologies


def _extract_from_pom_xml(content: str) -> list[Technology]:
    """Extract technologies from pom.xml with confidence."""
    technologies = []
    content_lower = content.lower()
    for pattern, (tech, conf) in _POM_TECHNOLOGIES.items():
        if pattern.lower() in content_lower:
            technologies.append(Technology(tech, conf, "pom.xml"))
    return technologies


def _extract_from_build_gradle(content: str) -> list[Technology]:
    """Extract technologies from build.gradle with confidence."""
    technologies = []
    content_lower = content.lower()
    for pattern, (tech, conf) in _GRADLE_TECHNOLOGIES.items():
        if pattern.lower() in content_lower:
            technologies.append(Technology(tech, conf, "build.gradle"))
    return technologies


def _extract_from_composer_json(content: str) -> list[Technology]:
    """Extract technologies from composer.json with confidence."""
    technologies = []
    try:
        data = json.loads(content)
        deps = {
            **data.get("require", {}),
            **data.get("require-dev", {}),
        }
        for pkg in deps:
            pkg_lower = pkg.lower()
            for pattern, (tech, conf) in _COMPOSER_TECHNOLOGIES.items():
                if pattern.lower() in pkg_lower:
                    technologies.append(Technology(tech, conf, "composer.json"))
                    break
    except Exception:
        pass
    return technologies


def _extract_from_package_json(content: str) -> list[Technology]:
    """Extract technologies from package.json with confidence."""
    technologies = []
    try:
        data = json.loads(content)
        deps = {
            **data.get("dependencies", {}),
            **data.get("devDependencies", {}),
        }
        for pkg in deps:
            pkg_lower = pkg.lower()
            for pattern, (tech, conf) in _PACKAGE_JSON_TECHNOLOGIES.items():
                if pattern.lower() in pkg_lower:
                    technologies.append(Technology(tech, conf, "package.json"))
                    break
    except Exception:
        pass
    return technologies


def _extract_from_pyproject_toml(content: str) -> list[Technology]:
    """Extract technologies from pyproject.toml with confidence."""
    technologies = []
    in_deps = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped in ('[tool.poetry.dependencies]', '[project.dependencies]', '[dependencies]'):
            in_deps = True
            continue
        if stripped.startswith('[') and in_deps:
            in_deps = False
        if in_deps and '=' in stripped:
            pkg = stripped.split('=')[0].strip().strip('"').lower()
            for pattern, (tech, conf) in _PYPROJECT_TECHNOLOGIES.items():
                if pattern in pkg:
                    technologies.append(Technology(tech, conf, "pyproject.toml"))
                    break
    return technologies


def _extract_from_requirements_txt(content: str) -> list[Technology]:
    """Extract technologies from requirements.txt with confidence."""
    technologies = []
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        # Strip version specifiers
        pkg = re.split(r'[>=<!\[\s;]', line)[0].strip().lower()
        for pattern, (tech, conf) in _REQUIREMENTS_TECHNOLOGIES.items():
            if pattern in pkg:
                technologies.append(Technology(tech, conf, "requirements.txt"))
                break
    return technologies


def _extract_from_dockerfile(content: str) -> list[Technology]:
    """Extract technologies from Dockerfile with confidence."""
    technologies = []
    for line in content.splitlines():
        line = line.strip()
        if not line or not line.startswith("FROM"):
            continue
        for pattern, (tech, conf) in _DOCKERFILE_TECHNOLOGIES.items():
            if pattern in line.lower():
                technologies.append(Technology(tech, conf, "Dockerfile"))
                break
    return technologies


def detect_technologies(repo_root: Path) -> dict:
    """
    Detect technologies using deterministic priority order.
    
    Returns:
        {
            "primary_language": str | None,
            "technologies": list[dict],
            "confidence": float,
            "evidence": list[str],
        }
    """
    all_files = _scan_files(repo_root)
    file_map = {f.name: f for f in all_files}
    
    detected: list[Technology] = []
    evidence: list[str] = []
    
    # Process in priority order
    for manifest_name in _MANIFEST_PRIORITY:
        if manifest_name in file_map:
            manifest_path = file_map[manifest_name]
            try:
                content = manifest_path.read_text(errors="ignore")
                
                if manifest_name == "go.mod":
                    detected.extend(_extract_from_go_mod(content))
                elif manifest_name == "Cargo.toml":
                    detected.extend(_extract_from_cargo_toml(content))
                elif manifest_name == "pom.xml":
                    detected.extend(_extract_from_pom_xml(content))
                elif manifest_name == "build.gradle":
                    detected.extend(_extract_from_build_gradle(content))
                elif manifest_name == "composer.json":
                    detected.extend(_extract_from_composer_json(content))
                elif manifest_name == "package.json":
                    detected.extend(_extract_from_package_json(content))
                elif manifest_name == "pyproject.toml":
                    detected.extend(_extract_from_pyproject_toml(content))
                elif manifest_name == "requirements.txt":
                    detected.extend(_extract_from_requirements_txt(content))
                
                if detected:
                    evidence.append(f"Found {manifest_name}")
                    break  # Stop at first match in priority order
                    
            except Exception as e:
                logger.warning(f"Failed to parse {manifest_name}: {e}")
    
    # Fallback to Dockerfile if no manifest found
    if not detected and "Dockerfile" in file_map:
        try:
            content = file_map["Dockerfile"].read_text(errors="ignore")
            detected.extend(_extract_from_dockerfile(content))
            if detected:
                evidence.append("Found Dockerfile")
        except Exception as e:
            logger.warning(f"Failed to parse Dockerfile: {e}")
    
    # Deduplicate and sort by confidence
    tech_map = {}
    for tech in detected:
        if tech.name not in tech_map or tech.confidence > tech_map[tech.name].confidence:
            tech_map[tech.name] = tech
    
    sorted_technologies = sorted(tech_map.values(), key=lambda x: x.confidence, reverse=True)
    
    # Calculate overall confidence
    overall_confidence = 0.0
    if sorted_technologies:
        overall_confidence = sorted_technologies[0].confidence
    
    # Determine primary language from technologies
    primary_language = None
    if sorted_technologies:
        primary_tech = sorted_technologies[0].name
        # Map technology to language
        tech_to_lang = {
            "Gin": "Go", "Fiber": "Go", "Echo": "Go", "Chi": "Go", "Go net/http": "Go",
            "Actix Web": "Rust", "Axum": "Rust", "Rocket": "Rust", "Warp": "Rust", "Tokio": "Rust",
            "Spring Boot": "Java", "Spring": "Java", "Quarkus": "Java", "Micronaut": "Java", "Jakarta EE": "Java",
            "Laravel": "PHP", "Symfony": "PHP", "Slim": "PHP", "Lumen": "PHP", "Yii": "PHP",
            "Express": "JavaScript", "Fastify": "JavaScript", "Koa": "JavaScript", "NestJS": "TypeScript",
            "Hapi": "JavaScript", "Hono": "TypeScript", "Elysia": "TypeScript",
            "FastAPI": "Python", "Django": "Python", "Flask": "Python", "Tornado": "Python",
            "Sanic": "Python", "aiohttp": "Python", "Starlette": "Python", "Falcon": "Python",
        }
        primary_language = tech_to_lang.get(primary_tech, primary_tech)
    
    return {
        "primary_language": primary_language,
        "technologies": [
            {
                "name": tech.name,
                "confidence": tech.confidence,
                "source": tech.source,
            }
            for tech in sorted_technologies
        ],
        "confidence": overall_confidence,
        "evidence": evidence,
    }
