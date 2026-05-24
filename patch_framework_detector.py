import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

# Framework detection rules
FRAMEWORK_RULES = {
    "FastAPI": {
        "deps": ["fastapi", "pydantic", "starlette"],
        "patterns": [r"from fastapi import", r"import fastapi", r"FastAPI\("],
        "files": ["main.py", "app.py", "asgi.py", "router.py"]
    },
    "Django": {
        "deps": ["django"],
        "patterns": [r"from django", r"import django"],
        "files": ["manage.py", "settings.py", "wsgi.py"]
    },
    "Flask": {
        "deps": ["flask"],
        "patterns": [r"from flask import Flask", r"import flask", r"Flask\("],
        "files": ["app.py", "wsgi.py"]
    },
    "Next.js": {
        "deps": ["next", "react-dom"],
        "files": ["next.config.js", "next.config.ts", "next.config.mjs", "app/layout.tsx", "pages/_app.tsx", "tailwind.config.ts"],
        "patterns": [r"from 'next/", r"from \"next/", r"export default nextConfig"]
    },
    "React": {
        "deps": ["react"],
        "patterns": [r"import React", r"from 'react'", r'from "react"', r"import {.*} from 'react'"],
        "extensions": [".tsx", ".jsx"]
    },
    "Vue": {
        "deps": ["vue"],
        "extensions": [".vue"],
        "patterns": [r"from 'vue'", r"from \"vue\""]
    },
    "Svelte": {
        "deps": ["svelte"],
        "extensions": [".svelte"]
    },
    "Astro": {
        "deps": ["astro"],
        "extensions": [".astro"],
        "files": ["astro.config.mjs", "astro.config.ts"]
    },
    "Tailwind CSS": {
        "deps": ["tailwindcss"],
        "files": ["tailwind.config.js", "tailwind.config.ts", "tailwind.config.cjs"],
        "patterns": [r"@tailwind base", r"@tailwind components", r"@tailwind utilities"]
    },
    "Spring Boot": {
        "deps": ["spring-boot-starter"],
        "patterns": [r"@SpringBootApplication", r"import org\.springframework"],
        "extensions": [".java", ".kt"]
    },
    "Electron": {
        "deps": ["electron"],
        "patterns": [r"BrowserWindow\(", r"app\.on\("]
    },
    "Celery": {
        "deps": ["celery"],
        "patterns": [r"Celery\(", r"@.*\.task", r"CELERY_BROKER", r"celery_app"],
        "files": ["celery.py", "celery_app.py", "tasks.py"]
    },
    "Redis": {
        "deps": ["redis", "ioredis"],
        "patterns": [r"Redis\(", r"redis\.", r"REDIS_URL"]
    },
    "Postgres": {
        "deps": ["psycopg2", "asyncpg", "pg", "sequelize", "typeorm"],
        "patterns": [r"postgresql://", r"postgres://", r"PostgreSQL"]
    },
    "Neo4j": {
        "deps": ["neo4j", "neo4j-driver"],
        "patterns": [r"bolt://", r"neo4j://", r"neo4j\."]
    },
}

INFRA_FRAMEWORKS = {"Postgres", "Redis", "Neo4j", "Celery", "Docker", "Kubernetes"}

def _scan_files(repo_root: Path) -> list[Path]:
    found = []
    ignored = {"node_modules", ".git", "venv", ".venv", "dist", "build", ".next", "__pycache__"}
    if not repo_root.exists():
        return found
    
    def _walk(current_path: Path, depth: int):
        if depth > 5:
            return
        try:
            for p in current_path.iterdir():
                if p.name in ignored:
                    continue
                if p.is_file():
                    found.append(p)
                elif p.is_dir():
                    _walk(p, depth + 1)
        except:
            pass

    _walk(repo_root, 1)
    return found

def detect_frameworks(repo_root: Path, current_state: dict = None) -> tuple[list[str], dict]:
    """
    Detects frameworks with strict evidence thresholds and confidence locking.
    Returns (detected_list, new_framework_state)
    """
    if current_state and current_state.get("locked"):
        # If locked, only return the locked candidate (we might enhance it, but let's just return it for now)
        return [current_state.get("candidate")], current_state

    detected = set()
    best_candidate = None
    max_confidence = 0.0
    evidence = []
    
    try:
        all_files = _scan_files(repo_root)
    except Exception:
        return [], {}
        
    file_names = {p.name for p in all_files}
    extensions = {p.suffix.lower() for p in all_files}
    
    all_deps = set()
    manifest_files = [f for f in all_files if f.name in {
        "package.json", "requirements.txt", "pyproject.toml", "Pipfile",
        "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts"
    }]
    
    for manifest_path in manifest_files:
        filename = manifest_path.name
        try:
            content = manifest_path.read_text(errors="ignore")
            if filename == "package.json":
                try:
                    data = json.loads(content)
                    deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                    all_deps.update(deps.keys())
                except: pass
            else:
                content_lower = content.lower()
                for framework_name, rule in FRAMEWORK_RULES.items():
                    for d in rule.get("deps", []):
                        if d.lower() in content_lower:
                            all_deps.add(d)
        except Exception as e:
            logger.warning(f"Failed to scan manifest {manifest_path}: {e}")

    for name, rule in FRAMEWORK_RULES.items():
        confidence = 0.0
        local_evidence = []

        has_dep = any(d in all_deps for d in rule.get("deps", []))
        if has_dep:
            confidence += 0.5
            local_evidence.append("Manifest Dependency")
        
        has_usage = False
        if any(f in file_names for f in rule.get("files", [])):
            has_usage = True
            confidence += 0.4
            local_evidence.append("Entrypoint Usage")
        
        if not has_usage and any(ext in extensions for ext in rule.get("extensions", [])):
            has_usage = True
            confidence += 0.2
            local_evidence.append("File Extensions")
            
        if not has_usage and "patterns" in rule:
            compiled = [re.compile(p) for p in rule["patterns"]]
            count = 0
            _SOURCE_EXTS = {".py", ".js", ".ts", ".tsx", ".jsx", ".go", ".java", ".rb", ".rs", ".kt"}
            for p in all_files:
                if p.suffix in _SOURCE_EXTS and p.stat().st_size < 200_000:
                    try:
                        content = p.read_text(errors="ignore")
                        if any(pat.search(content) for pat in compiled):
                            has_usage = True
                            confidence += 0.3
                            local_evidence.append("Code Pattern")
                            break
                    except:
                        pass
                    count += 1
                    if count >= 50:
                        break

        is_infra = name in INFRA_FRAMEWORKS
        if (has_dep and has_usage) or (is_infra and has_usage):
            detected.add(name)
            if not is_infra and confidence > max_confidence:
                max_confidence = confidence
                best_candidate = name
                evidence = local_evidence
            
    all_filenames = {p.name for p in all_files}
    if any(df in all_filenames for df in ["Dockerfile", "docker-compose.yml", "docker-compose.yaml"]):
        detected.add("Docker")
    if "go.mod" in all_filenames: detected.add("Go Modules")
    if "Cargo.toml" in all_filenames: detected.add("Rust Cargo")
    
    for f in all_files:
        if f.suffix in {".yaml", ".yml"}:
            try:
                sample = f.read_text(errors="ignore")[:1000].lower()
                if "apiversion:" in sample:
                    detected.add("Kubernetes")
                    break
            except: pass

    res = sorted(list(detected))
    
    new_state = {}
    if best_candidate:
        new_state = {
            "candidate": best_candidate,
            "confidence": max_confidence,
            "evidence_sources": evidence,
            "locked": max_confidence >= 0.8
        }
    elif not res and any(ext in extensions for ext in {".html", ".css", ".js"}):
        res = ["Static HTML/CSS/JavaScript"]
        new_state = {
            "candidate": "Static HTML/CSS/JavaScript",
            "confidence": 0.5,
            "evidence_sources": ["File Extensions"],
            "locked": False
        }

    return res, new_state
