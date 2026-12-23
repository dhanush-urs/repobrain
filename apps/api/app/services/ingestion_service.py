from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.branch import Branch
from app.db.models.file import File
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.repository import Repository
from app.parsers.file_classifier import classify_file
from app.parsers.framework_detector import detect_frameworks
from app.parsers.language_detector import detect_file_language, detect_languages
from app.utils.file_utils import count_lines, is_probably_text_file, iter_repo_files, safe_read_text
from app.utils.git_utils import clone_repository
from app.utils.hashing import sha256_file


import logging as _logging
_ingest_logger = _logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Languages with available semantic parsers (AST extraction)
# Only these languages should require semantic symbols for readiness.
# ---------------------------------------------------------------------------
LANGUAGES_WITH_PARSERS: frozenset[str] = frozenset({
    "python",
    "typescript",
    "javascript",
    "java",
    "go",
})

# ---------------------------------------------------------------------------
# Config-file → framework_hints injection map
# Applied during INGEST so stack detection works without waiting for PARSE.
# key: exact filename (basename) → value: framework hint token(s)
# ---------------------------------------------------------------------------
_CONFIG_HINTS: dict[str, list[str]] = {
    # JavaScript/TypeScript ecosystem
    "package.json":           [],  # refined by content scan below
    "next.config.js":         ["next"],
    "next.config.ts":         ["next"],
    "next.config.mjs":        ["next"],
    "nuxt.config.ts":         ["nuxt"],
    "nuxt.config.js":         ["nuxt"],
    "vite.config.ts":         ["vite"],
    "vite.config.js":         ["vite"],
    "vite.config.mjs":        ["vite"],
    "angular.json":           ["angular"],
    "svelte.config.js":       ["svelte"],
    "svelte.config.ts":       ["svelte"],
    "astro.config.mjs":       ["astro"],
    "astro.config.ts":        ["astro"],
    "remix.config.js":        ["remix"],
    "gatsby-config.js":       ["gatsby"],
    "gatsby-config.ts":       ["gatsby"],
    "nest-cli.json":          ["nestjs"],
    "tailwind.config.js":     ["tailwindcss"],
    "tailwind.config.ts":     ["tailwindcss"],
    "tailwind.config.cjs":    ["tailwindcss"],
    # Python ecosystem
    "manage.py":              ["django"],
    "wsgi.py":                ["django", "flask"],  # narrowed by content
    "asgi.py":                ["fastapi", "django"],
    # Java/JVM — only emit Spring when manifests explicitly depend on org.springframework
    "pom.xml":                [],
    "build.gradle":           [],
    "build.gradle.kts":       [],
    "application.properties": [],
    "application.yml":        [],
    "application.yaml":       [],
    # Go
    "go.mod":                 ["go modules"],
    # Rust
    "Cargo.toml":             ["rust cargo"],
    # Infrastructure
    "Dockerfile":             ["docker"],
    "docker-compose.yml":     ["docker"],
    "docker-compose.yaml":    ["docker"],
    "compose.yml":            ["docker"],
    "compose.yaml":           ["docker"],
    "helmfile.yaml":          ["helm"],
    "Chart.yaml":             ["helm"],
    "Pulumi.yaml":            ["pulumi"],
    "Pulumi.yml":             ["pulumi"],
    # CI/CD
    "Jenkinsfile":            ["jenkins"],
    ".travis.yml":            ["travis"],
    "sonar-project.properties": ["sonarqube"],
    # Observability
    "prometheus.yml":         ["prometheus"],
    "prometheus.yaml":        ["prometheus"],
}

# package.json dependency keys → framework hint tokens
# Checked when package.json content is available during ingest.
_NPM_DEP_HINTS: dict[str, str] = {
    "next":           "next",
    "react":          "react",
    "vue":            "vue",
    "@angular/core":  "angular",
    "svelte":         "svelte",
    "astro":          "astro",
    "nuxt":           "nuxt",
    "remix":          "remix",
    "gatsby":         "gatsby",
    "tailwindcss":    "tailwindcss",
    "vite":           "vite",
    "express":        "express",
    "fastify":        "fastify",
    "@nestjs/core":   "nestjs",
    "koa":            "koa",
    "hapi":           "hapi",
    "electron":       "electron",
    "redis":          "redis",
    "ioredis":        "redis",
    "pg":             "postgres",
    "mongoose":       "mongoose",
    "prisma":         "prisma",
    "typeorm":        "typeorm",
    "sequelize":      "sequelize",
    "drizzle-orm":    "drizzle",
    "@prisma/client": "prisma",
    "bullmq":         "bullmq",
    "bull":           "bull",
}

# requirements.txt / pyproject.toml package prefixes → framework hint tokens
_PY_DEP_HINTS: dict[str, str] = {
    "fastapi":             "fastapi",
    "django":              "django",
    "flask":               "flask",
    "starlette":           "starlette",
    "uvicorn":             "fastapi",
    "gunicorn":            "flask",
    "sqlalchemy":          "sqlalchemy",
    "alembic":             "alembic",
    "pydantic":            "pydantic",
    "celery":              "celery",
    "redis":               "redis",
    "psycopg2":            "postgres",
    "asyncpg":             "postgres",
    "motor":               "mongodb",
    "pymongo":             "mongodb",
    "langchain":           "langchain",
    "openai":              "openai",
    "anthropic":           "anthropic",
    "transformers":        "transformers",
    "torch":               "pytorch",
    "tensorflow":          "tensorflow",
    "scikit-learn":        "scikit-learn",
    "numpy":               "numpy",
    "pandas":              "pandas",
    "prefect":             "prefect",
    "airflow":             "airflow",
    "dagster":             "dagster",
    "sanic":               "sanic",
    "aiohttp":             "aiohttp",
    "tornado":             "tornado",
    "litestar":            "litestar",
    "dramatiq":            "dramatiq",
}


def _ingest_framework_hints(path: Path, text: str | None) -> str | None:
    """
    Return a comma-separated framework_hints string for a file if it is a
    well-known config/manifest. Called during INGEST so stack detection works
    without waiting for the PARSE stage.
    """
    import json as _json
    basename = path.name
    hints: list[str] = []

    # Static filename → hints
    static = _CONFIG_HINTS.get(basename)
    if static is not None:
        hints.extend(static)

    # .tf / .hcl anywhere → terraform
    if path.suffix in (".tf", ".hcl"):
        hints.append("terraform")

    # .github/workflows → github-actions
    if ".github" in path.parts and "workflows" in path.parts:
        hints.append("github-actions")

    # nginx config files
    if basename in ("nginx.conf", "default.conf") or "/nginx/" in str(path):
        hints.append("nginx")

    # Content-driven refinement for text files
    if text and basename == "package.json":
        hints.clear()  # rebuild from actual deps
        try:
            data = _json.loads(text)
            all_deps = {
                **data.get("dependencies", {}),
                **data.get("devDependencies", {}),
            }
            for pkg, hint in _NPM_DEP_HINTS.items():
                if pkg in all_deps:
                    hints.append(hint)
        except Exception:
            pass

    elif text and basename in ("requirements.txt", "Pipfile"):
        hints.clear()
        text_lower = text.lower()
        for pkg, hint in _PY_DEP_HINTS.items():
            if pkg in text_lower:
                hints.append(hint)

    elif text and basename == "pyproject.toml":
        hints.clear()
        text_lower = text.lower()
        for pkg, hint in _PY_DEP_HINTS.items():
            if pkg in text_lower:
                hints.append(hint)

    elif text and basename in ("pom.xml", "build.gradle", "build.gradle.kts"):
        import re as _re
        cleaned_manifest = _re.sub(r"<!--.*?-->", " ", text, flags=_re.DOTALL)
        cleaned_manifest = _re.sub(r"//[^\n]*", " ", cleaned_manifest)
        lower_m = cleaned_manifest.lower()
        if "org.springframework.boot" in lower_m or "spring-boot-starter" in lower_m:
            hints = ["spring boot"]
        elif "org.springframework" in lower_m:
            hints = ["spring"]
        elif "io.quarkus" in lower_m:
            hints = ["quarkus"]
        elif "io.micronaut" in lower_m:
            hints = ["micronaut"]

    if not hints:
        return None
    # Deduplicate preserving order
    seen: set[str] = set()
    unique = [h for h in hints if not (h in seen or seen.add(h))]  # type: ignore[func-returns-value]
    return ", ".join(unique)

class IngestionService:
    def __init__(self, db: Session):
        self.db = db

    def is_repository_ready(self, repository_id: str) -> bool:
        """
        Authoritative single source of truth for repository readiness.
        Verifies all ingestion artifacts are present.
        """
        from sqlalchemy import select, func
        from app.db.models.repository import Repository
        from app.db.models.file import File
        from app.db.models.symbol import Symbol
        from app.db.models.embedding_chunk import EmbeddingChunk
        from app.db.models.dependency_edge import DependencyEdge

        repo = self.db.get(Repository, repository_id)
        if not repo:
            return False

        # 1. Must have files
        file_count = self.db.scalar(select(func.count(File.id)).where(File.repository_id == repository_id))
        if file_count == 0:
            return False

        # 2. Must have symbols (AST) if supported language
        symbol_count = 0
        if repo.primary_language and repo.primary_language.lower() in LANGUAGES_WITH_PARSERS:
            symbol_count = self.db.scalar(select(func.count(Symbol.id)).where(Symbol.repository_id == repository_id))
            if symbol_count == 0:
                return False

        # 3. Must have embeddings (unless huge repo > 50000 files)
        if file_count <= 50000:
            embed_count = self.db.scalar(select(func.count(EmbeddingChunk.id)).where(EmbeddingChunk.repository_id == repository_id))
            if embed_count == 0:
                return False

        # 4. Must have graph edges if symbols exist
        if symbol_count and symbol_count > 0:
            edge_count = self.db.scalar(select(func.count(DependencyEdge.id)).where(DependencyEdge.repository_id == repository_id))
            # Some repos might genuinely have 0 edges if it's just a bunch of standalone scripts, 
            # but usually there should be some. We won't strictly enforce > 0 edges to avoid false negatives.
            pass

        return True

    def clone_and_snapshot(
        self,
        repository: Repository,
        branch: str | None = None,
    ) -> tuple[Path, str, RepoSnapshot]:
        local_path, commit_sha = clone_repository(
            repo_url=repository.repo_url,
            repository_id=repository.id,
            branch=branch or repository.default_branch,
        )

        snapshot = RepoSnapshot(
            repository_id=repository.id,
            branch_name=branch or repository.default_branch or "HEAD",
            commit_sha=commit_sha,
            local_path=str(local_path),
        )

        self.db.add(snapshot)
        self.db.commit()
        self.db.refresh(snapshot)

        existing_branch = self.db.scalar(
            select(Branch).where(
                Branch.repository_id == repository.id,
                Branch.name == snapshot.branch_name,
            )
        )

        if not existing_branch:
            repo_branch = Branch(
                repository_id=repository.id,
                name=snapshot.branch_name,
                latest_commit_sha=commit_sha,
            )
            self.db.add(repo_branch)
        else:
            existing_branch.latest_commit_sha = commit_sha

        repository.default_branch = snapshot.branch_name
        repository.local_path = str(local_path)

        self.db.commit()

        return local_path, commit_sha, snapshot

    def detect_repo_metadata(self, repository: Repository, repo_root: Path) -> dict:
        language_data = detect_languages(repo_root)
        
        import json
        current_state = {}
        if repository.framework_state:
            try:
                current_state = json.loads(repository.framework_state)
            except: pass
            
        frameworks, new_state = detect_frameworks(repo_root, current_state)

        repository.primary_language = language_data["primary_language"]
        repository.detected_languages = ", ".join(language_data["language_counts"].keys())
        repository.detected_frameworks = ", ".join(frameworks)
        
        total_files = language_data["total_detected_code_files"]
        if total_files < 1000:
            repository.repo_tier = "small"
        elif total_files < 5000:
            repository.repo_tier = "medium"
        elif total_files < 15000:
            repository.repo_tier = "large"
        else:
            repository.repo_tier = "huge"

        if new_state:
            repository.framework_state = json.dumps(new_state)

        self.db.commit()

        return {
            "primary_language": repository.primary_language,
            "detected_languages": language_data["language_counts"],
            "detected_frameworks": repository.detected_frameworks,
            "framework_state": new_state,
            "total_detected_code_files": language_data["total_detected_code_files"],
        }

    def ingest_file_inventory(self, repository: Repository, repo_root: Path) -> int:
        repo_id = repository.id

        # ── Diagnostics: log what iter_repo_files actually discovers ──────────
        _ingest_logger.info(
            "[ingest_svc] repo=%s SCAN STARTED repo_root=%s exists=%s",
            repo_id, repo_root, repo_root.exists() if repo_root else False,
        )

        # Sanity-check the root path before scanning
        if not repo_root or not repo_root.exists():
            _ingest_logger.error(
                "[ingest_svc] repo=%s repo_root does not exist: %s", repo_id, repo_root
            )
            raise ValueError(f"repo_root does not exist: {repo_root}")

        # Quick raw count (os.walk) to compare against iter_repo_files
        import os as _os
        raw_count = sum(len(files) for _, _, files in _os.walk(str(repo_root)))
        _ingest_logger.info(
            "[ingest_svc] repo=%s RAW FILE COUNT (os.walk) = %d", repo_id, raw_count
        )

        total_files = 0
        error_files = 0
        inserted = 0
        _BATCH = 500
        batch: list[File] = []

        # Per-stage diagnostic counters
        _stat_symlink = 0
        _stat_ignored_dir = 0
        _stat_not_text = 0
        _stat_vendor = 0
        _stat_generated = 0
        _stat_by_kind: dict[str, int] = {}
        _stat_by_lang: dict[str, int] = {}
        _stat_content_extracted = 0
        _stat_metadata_only = 0
        _stat_discovered = 0

        _MAX_STATUS_LEN = 50

        # ATOMIC SWAP: delete old records before we start streaming new ones
        self.db.query(File).filter(File.repository_id == repo_id).delete()
        self.db.commit()

        for path in iter_repo_files(repo_root):
            try:
                if not path.is_file():
                    continue

                relative_path = path.relative_to(repo_root)
                relative_path_str = str(relative_path)
                suffix = path.suffix.lower() or None

                file_meta = classify_file(relative_path, repo_root=repo_root)

                is_text = is_probably_text_file(path)
                language = None
                text = ""
                line_count = 0

                if is_text:
                    language = detect_file_language(relative_path)
                    text = safe_read_text(path)
                    line_count = count_lines(text) if text else 0

                should_parse = (
                    (file_meta["file_kind"] in {
                        "source", "test", "config", "build", "script", "doc",
                        "markup", "style", "data"
                    } or is_text)
                    and not file_meta["is_vendor"]
                    and not file_meta["is_generated"]
                )

                if file_meta["file_kind"] == "asset" and not is_text:
                    parse_status = "metadata_only: BINARY_ASSET"
                    _stat_metadata_only += 1
                elif should_parse:
                    parse_status = "content_extracted"
                    _stat_content_extracted += 1
                else:
                    parse_status = "discovered: UNSUPPORTED_LANGUAGE"
                    _stat_discovered += 1

                # Track per-kind and per-language for diagnostics
                _stat_by_kind[file_meta["file_kind"]] = _stat_by_kind.get(file_meta["file_kind"], 0) + 1
                if language:
                    _stat_by_lang[language] = _stat_by_lang.get(language, 0) + 1
                if file_meta["is_vendor"]:
                    _stat_vendor += 1
                if file_meta["is_generated"]:
                    _stat_generated += 1

                parse_status = parse_status[:_MAX_STATUS_LEN]

                try:
                    size_bytes = path.stat().st_size
                except OSError:
                    size_bytes = 0

                try:
                    checksum = sha256_file(path)
                except Exception:
                    checksum = None

                # Inject framework_hints for config/manifest files during ingest.
                # This ensures stack detection works without waiting for PARSE.
                ingest_hints: str | None = None
                if file_meta["file_kind"] in {"build", "config"} or path.name in _CONFIG_HINTS:
                    ingest_hints = _ingest_framework_hints(path, text if is_text else None)

                batch.append(File(
                    repository_id=repo_id,
                    path=relative_path_str,
                    content=text or None,
                    language=language,
                    extension=suffix,
                    file_kind=file_meta["file_kind"],
                    size_bytes=size_bytes,
                    line_count=line_count,
                    is_generated=file_meta["is_generated"],
                    is_test=file_meta["is_test"],
                    is_config=file_meta["is_config"],
                    is_doc=file_meta["is_doc"],
                    is_vendor=file_meta["is_vendor"],
                    parse_status=parse_status,
                    checksum=checksum,
                    framework_hints=ingest_hints,
                ))
                total_files += 1

                if len(batch) >= _BATCH:
                    try:
                        self.db.add_all(batch)
                        self.db.flush()
                        self.db.commit()
                        inserted += len(batch)
                        _ingest_logger.info(
                            "[ingest_svc] repo=%s batch committed (%d files so far)",
                            repo_id, inserted,
                        )
                    except Exception as bulk_err:
                        _ingest_logger.warning(
                            "[ingest_svc] repo=%s bulk insert failed, falling back per-row: %s",
                            repo_id, bulk_err
                        )
                        self.db.rollback()
                        for row in batch:
                            try:
                                self.db.add(row)
                                self.db.commit()
                                inserted += 1
                            except Exception as row_err:
                                _ingest_logger.warning(
                                    "[ingest_svc] repo=%s per-row insert failed for %s: %s",
                                    repo_id, getattr(row, "path", "?"), row_err
                                )
                                self.db.rollback()
                    batch = []

            except Exception as e:
                error_files += 1
                _ingest_logger.warning(
                    "[ingest_svc] repo=%s skipped file %s: %s(%s)",
                    repo_id, path, type(e).__name__, e
                )

        # ── Comprehensive scan diagnostics ────────────────────────────────────
        _ingest_logger.info(
            "[ingest_svc] repo=%s SCAN COMPLETE: "
            "iter_files=%d  raw_os_walk=%d  errors=%d  inserted=%d  "
            "content_extracted=%d  metadata_only=%d  discovered=%d  "
            "vendor=%d  generated=%d",
            repo_id, total_files, raw_count, error_files, inserted,
            _stat_content_extracted, _stat_metadata_only, _stat_discovered,
            _stat_vendor, _stat_generated,
        )
        _ingest_logger.info(
            "[ingest_svc] repo=%s FILE_KIND_BREAKDOWN %s",
            repo_id, _stat_by_kind,
        )
        _ingest_logger.info(
            "[ingest_svc] repo=%s LANGUAGE_BREAKDOWN %s",
            repo_id, dict(sorted(_stat_by_lang.items(), key=lambda x: -x[1])[:20]),
        )

        if total_files == 0 and raw_count > 0:
            _ingest_logger.error(
                "[ingest_svc] repo=%s FILTER BUG DETECTED: iter_repo_files=0 but os.walk=%d. "
                "Check IGNORED_DIRS vs repo_root path components. repo_root=%s",
                repo_id, raw_count, repo_root,
            )

        # Insert any remaining files in the last batch
        if batch:
            try:
                self.db.add_all(batch)
                self.db.flush()
                self.db.commit()
                inserted += len(batch)
            except Exception as bulk_err:
                self.db.rollback()
                for row in batch:
                    try:
                        self.db.add(row)
                        self.db.commit()
                        inserted += 1
                    except Exception:
                        self.db.rollback()

        # ── CRITICAL: re-fetch repository to avoid stale-object bug ──────────
        # After multiple batch commits, SQLAlchemy expires the ORM object.
        # Refreshing ensures we don't write a stale value and that the commit
        # doesn't fail with DetachedInstanceError.
        try:
            # Use a direct SQL UPDATE to guarantee atomicity regardless of ORM state
            from sqlalchemy import update as _update
            self.db.execute(
                _update(Repository)
                .where(Repository.id == repo_id)
                .values(total_files=total_files)
            )
            self.db.commit()
            # Also sync the in-memory object so callers see the correct value
            repository.total_files = total_files
            _ingest_logger.info(
                "[ingest_svc] repo=%s total_files=%d PERSISTED via direct SQL UPDATE",
                repo_id, total_files,
            )
        except Exception as count_err:
            _ingest_logger.error(
                "[ingest_svc] repo=%s FAILED to persist total_files=%d: %s",
                repo_id, total_files, count_err,
            )
            self.db.rollback()
            # Set on the in-memory object anyway so the caller has the right value
            try:
                repository.total_files = total_files
            except Exception:
                pass

        if error_files:
            _ingest_logger.info(
                "[ingest_svc] repo=%s ingest finished: %d ingested, %d skipped",
                repo_id, total_files, error_files,
            )

        return total_files




    def iter_ingest_file_inventory(self, repository: Repository, repo_root: Path):
        repo_id = repository.id
        from typing import Generator

        _ingest_logger.info("[ingest_svc] repo=%s SCAN STARTED repo_root=%s exists=%s", repo_id, repo_root, repo_root.exists() if repo_root else False)
        if not repo_root or not repo_root.exists():
            raise ValueError(f"repo_root does not exist: {repo_root}")

        import os as _os
        raw_count = sum(len(files) for _, _, files in _os.walk(str(repo_root)))
        _ingest_logger.info("[ingest_svc] repo=%s RAW FILE COUNT (os.walk) = %d", repo_id, raw_count)

        total_files = 0
        error_files = 0
        inserted = 0
        _BATCH = 500
        batch: list[File] = []

        # Load existing files to avoid re-processing unchanged files
        existing_files = {
            f.path: f for f in self.db.query(File).filter(File.repository_id == repo_id).all()
        }
        seen_paths = set()
        parser_version = "2026.12.v6"
        repo_metrics = repository.analysis_metrics if isinstance(repository.analysis_metrics, dict) else {}
        force_reparse = repo_metrics.get("parser_version") != parser_version

        for path in iter_repo_files(repo_root):
            try:
                if not path.is_file(): continue
                relative_path = path.relative_to(repo_root)
                relative_path_str = str(relative_path)
                seen_paths.add(relative_path_str)
                
                try:
                    size_bytes = path.stat().st_size
                except OSError:
                    size_bytes = 0

                try:
                    checksum = sha256_file(path)
                except Exception:
                    checksum = None

                file_meta = classify_file(relative_path, repo_root=repo_root)
                existing_file = existing_files.get(relative_path_str)
                meta_changed = bool(
                    existing_file and (
                        existing_file.file_kind != file_meta["file_kind"]
                        or bool(existing_file.is_generated) != bool(file_meta["is_generated"])
                        or bool(existing_file.is_test) != bool(file_meta["is_test"])
                        or bool(existing_file.is_config) != bool(file_meta["is_config"])
                        or bool(existing_file.is_doc) != bool(file_meta["is_doc"])
                        or bool(existing_file.is_vendor) != bool(file_meta["is_vendor"])
                    )
                )
                if (
                    existing_file
                    and not force_reparse
                    and not meta_changed
                    and existing_file.checksum == checksum
                    and checksum is not None
                    and existing_file.parse_status != "content_extracted"
                    and not (existing_file.parse_status or "").startswith("failed")
                ):
                    # File hasn't changed and classification matches current rules
                    total_files += 1
                    continue

                suffix = path.suffix.lower() or None
                is_text = is_probably_text_file(path)
                language = None
                text = ""
                line_count = 0

                if is_text:
                    language = detect_file_language(relative_path)
                    text = safe_read_text(path)
                    line_count = count_lines(text) if text else 0

                is_minified_bundle = (
                    suffix in {".js", ".mjs", ".cjs", ".css"}
                    and size_bytes > 200_000
                    and (size_bytes / max(line_count, 1)) > 300
                )
                should_parse = (
                    (file_meta["file_kind"] in {"source", "test", "config", "build", "script", "doc", "markup", "style", "data"} or is_text)
                    and not file_meta["is_vendor"]
                    and not file_meta["is_generated"]
                    and not is_minified_bundle
                )

                if file_meta["file_kind"] == "asset" and not is_text:
                    parse_status = "metadata_only: BINARY_ASSET"
                elif should_parse:
                    parse_status = "content_extracted"
                else:
                    parse_status = "discovered: UNSUPPORTED_LANGUAGE"

                ingest_hints = None
                if file_meta["file_kind"] in {"build", "config"} or path.name in _CONFIG_HINTS:
                    ingest_hints = _ingest_framework_hints(path, text if is_text else None)

                if existing_file:
                    # Update existing
                    existing_file.content = text or None
                    existing_file.language = language
                    existing_file.extension = suffix
                    existing_file.file_kind = file_meta["file_kind"]
                    existing_file.size_bytes = size_bytes
                    existing_file.line_count = line_count
                    existing_file.is_generated = file_meta["is_generated"]
                    existing_file.is_test = file_meta["is_test"]
                    existing_file.is_config = file_meta["is_config"]
                    existing_file.is_doc = file_meta["is_doc"]
                    existing_file.is_vendor = file_meta["is_vendor"]
                    existing_file.parse_status = parse_status
                    existing_file.checksum = checksum
                    existing_file.framework_hints = ingest_hints
                    batch.append(existing_file)
                else:
                    # Create new
                    file_obj = File(
                        repository_id=repo_id,
                        path=relative_path_str,
                        content=text or None,
                        language=language,
                        extension=suffix,
                        file_kind=file_meta["file_kind"],
                        size_bytes=size_bytes,
                        line_count=line_count,
                        is_generated=file_meta["is_generated"],
                        is_test=file_meta["is_test"],
                        is_config=file_meta["is_config"],
                        is_doc=file_meta["is_doc"],
                        is_vendor=file_meta["is_vendor"],
                        parse_status=parse_status,
                        checksum=checksum,
                        framework_hints=ingest_hints,
                    )
                    batch.append(file_obj)
                    
                total_files += 1

                if len(batch) >= _BATCH:
                    try:
                        self.db.add_all(batch)
                        self.db.flush()
                        self.db.commit()
                        inserted += len(batch)
                        _ingest_logger.info("[ingest_svc] repo=%s batch committed (%d files)", repo_id, inserted)
                        yield batch
                    except Exception as bulk_err:
                        self.db.rollback()
                        for row in batch:
                            try:
                                self.db.add(row)
                                self.db.commit()
                                inserted += 1
                                yield [row]
                            except Exception:
                                self.db.rollback()
                    batch = []

            except Exception as e:
                error_files += 1

        if batch:
            try:
                self.db.add_all(batch)
                self.db.flush()
                self.db.commit()
                inserted += len(batch)
                yield batch
            except Exception:
                self.db.rollback()
                for row in batch:
                    try:
                        self.db.add(row)
                        self.db.commit()
                        inserted += 1
                        yield [row]
                    except Exception:
                        self.db.rollback()

        try:
            from sqlalchemy import update as _update, delete as _delete
            
            # Delete orphaned files
            orphans = [p for p in existing_files if p not in seen_paths]
            if orphans:
                # Chunk deletions
                chunk_size = 500
                for i in range(0, len(orphans), chunk_size):
                    self.db.execute(
                        _delete(File).where(
                            File.repository_id == repo_id,
                            File.path.in_(orphans[i:i + chunk_size])
                        )
                    )
                self.db.commit()

            self.db.execute(_update(Repository).where(Repository.id == repo_id).values(total_files=total_files))
            self.db.commit()
            repository.total_files = total_files
        except Exception as count_err:
            self.db.rollback()

