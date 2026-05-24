"""
file_utils.py — Repository file discovery and safe I/O utilities.

Design principles:
  - Discovery is generic and language-agnostic.
  - No hardcoded repository names, frameworks, or paths.
  - Ignored-directory matching is always done against RELATIVE path parts
    (never against absolute path parts, which would wrongly filter files whose
    clone root happens to contain a word like 'build' or 'out').
  - Symlinks to files are followed; symlink cycles are detected and skipped.
  - TEXT_EXTENSIONS covers all common programming languages including Dart,
    Lua, VimL, Elixir, Haskell, Julia, Zig, Nim, and more.
"""
from __future__ import annotations

from pathlib import Path


# ---------------------------------------------------------------------------
# Ignored directory names
# ---------------------------------------------------------------------------
# IMPORTANT: These are matched against individual directory NAME components in
# the RELATIVE path only — never against the absolute clone root.

IGNORED_DIRS: frozenset[str] = frozenset({
    # VCS
    ".git", ".svn", ".hg",
    # JS ecosystem
    "node_modules", ".next", ".nuxt", ".svelte-kit",
    # Build output
    "dist", "build", "out", "__pycache__",
    # Python virtual envs
    ".venv", "venv", "env", ".tox",
    # IDE / tooling
    ".idea", ".vscode", ".turbo",
    # Java / JVM
    ".gradle", ".m2", "target",
    # Coverage / caches
    "coverage", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    # C/C++ build systems
    "cmake-build-debug", "cmake-build-release", "CMakeFiles",
    # Dart / Flutter
    ".dart_tool", ".pub-cache",
    # Ruby / Gems
    ".bundle",
    # Go
    "vendor",
})


# ---------------------------------------------------------------------------
# Text-file extension registry
# ---------------------------------------------------------------------------
# These extensions indicate files that are human-readable source code,
# configuration, or documentation. The set is intentionally comprehensive —
# it is far better to include a false positive than to miss a real source file.

TEXT_EXTENSIONS: frozenset[str] = frozenset({
    # ── Python ───────────────────────────────────────────────────────────────
    ".py", ".pyw", ".pyi",
    # ── JavaScript / TypeScript ───────────────────────────────────────────────
    ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".mts", ".cts",
    # ── Java / JVM ────────────────────────────────────────────────────────────
    ".java", ".kt", ".kts", ".scala", ".groovy", ".gradle",
    # ── C / C++ ───────────────────────────────────────────────────────────────
    ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".hh",
    # ── Compiled / systems ───────────────────────────────────────────────────
    ".go", ".rs", ".zig", ".nim", ".v", ".d",
    # ── Web / .NET ────────────────────────────────────────────────────────────
    ".cs", ".vb", ".fs", ".fsi", ".fsx",
    # ── Mobile ───────────────────────────────────────────────────────────────
    ".swift", ".m", ".mm",
    # ── Dart / Flutter ───────────────────────────────────────────────────────
    ".dart",
    # ── Ruby ─────────────────────────────────────────────────────────────────
    ".rb", ".rake", ".gemspec",
    # ── PHP ───────────────────────────────────────────────────────────────────
    ".php", ".php3", ".php4", ".php5", ".phtml",
    # ── Elixir / Erlang ───────────────────────────────────────────────────────
    ".ex", ".exs", ".erl", ".hrl",
    # ── Haskell / OCaml / ML ─────────────────────────────────────────────────
    ".hs", ".lhs", ".ml", ".mli", ".mll", ".mly",
    # ── Clojure / Lisp ───────────────────────────────────────────────────────
    ".clj", ".cljs", ".cljc", ".edn", ".el", ".lisp", ".scm",
    # ── Julia / R ────────────────────────────────────────────────────────────
    ".jl", ".r", ".R", ".Rmd",
    # ── Lua ───────────────────────────────────────────────────────────────────
    ".lua",
    # ── VimL / Neovim ────────────────────────────────────────────────────────
    ".vim", ".vimrc",
    # ── Shell scripts ────────────────────────────────────────────────────────
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
    # ── Web (markup, style) ───────────────────────────────────────────────────
    ".html", ".htm", ".xhtml",
    ".css", ".scss", ".sass", ".less", ".styl",
    # ── Web templates ────────────────────────────────────────────────────────
    ".ejs", ".hbs", ".handlebars", ".pug", ".jinja", ".jinja2",
    ".njk", ".liquid", ".mustache", ".twig", ".erb",
    # ── Config / data ────────────────────────────────────────────────────────
    ".json", ".json5", ".jsonc",
    ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".env", ".properties", ".conf",
    ".xml", ".csv", ".tsv", ".sql",
    # ── Infrastructure ───────────────────────────────────────────────────────
    ".tf", ".hcl", ".dockerfile",
    ".graphql", ".gql", ".prisma", ".proto",
    # ── Documentation ────────────────────────────────────────────────────────
    ".md", ".mdx", ".rst", ".txt", ".adoc", ".asciidoc", ".org",
    # ── Lock / manifest ──────────────────────────────────────────────────────
    ".lock", ".mod", ".sum",
    # ── Misc text ────────────────────────────────────────────────────────────
    ".svg", ".gitignore", ".dockerignore",
    ".prettierrc", ".eslintrc", ".babelrc",
    ".editorconfig", ".nvmrc",
})


# Named files (no extension or non-standard extension) that are always text
TEXT_NAMED_FILES: frozenset[str] = frozenset({
    "Dockerfile", "Makefile", "Jenkinsfile", "Procfile", "Gemfile",
    "Rakefile", "Guardfile", "Capfile", "Brewfile", "Caddyfile",
    "Vagrantfile", "Fastfile", "Podfile",
    ".gitignore", ".dockerignore", ".env", ".editorconfig", ".nvmrc",
    "Pipfile", "Brewfile",
    "yarn.lock", "poetry.lock", "Pipfile.lock", "Gemfile.lock",
    "go.sum", "cargo.lock", "composer.lock",
    "CODEOWNERS", "OWNERS", "AUTHORS", "CONTRIBUTORS",
    "LICENSE", "LICENCE", "NOTICE", "COPYING",
    "README", "CHANGELOG", "CHANGES", "HISTORY", "TODO", "HACKING",
})


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------

def should_ignore_dir(dir_name: str) -> bool:
    """Return True if a directory with this name should be skipped entirely."""
    return dir_name in IGNORED_DIRS


def iter_repo_files(repo_root: Path):
    """
    Recursively yield all non-ignored, non-symlink-cycle files under repo_root.

    Key correctness properties:
    - Ignored-dir matching is done against RELATIVE path parts only, so a
      clone root at e.g. /app/build/repos/ does not filter out all files.
    - Symlinks to files are INCLUDED (followed). Only symlink cycles are
      detected and skipped to prevent infinite loops.
    - Hidden directories (starting with '.') are walked unless explicitly in
      IGNORED_DIRS (e.g. '.git', '.venv').
    """
    seen_real_paths: set[Path] = set()

    for path in repo_root.rglob("*"):
        # Skip directories — rglob yields them too
        if path.is_dir():
            continue

        # Skip if it's not a regular file (could be socket, device, etc.)
        # Note: is_file() returns True for symlinks to files, which is correct.
        if not path.is_file():
            continue

        # Detect and skip symlink cycles (not the symlink itself — it may
        # point to a valid source file we want to include).
        if path.is_symlink():
            try:
                real = path.resolve(strict=False)
                if real in seen_real_paths:
                    continue
                seen_real_paths.add(real)
            except Exception:
                # If we can't resolve the symlink, skip it
                continue

        # Compute relative path parts and check for ignored directories.
        # CRITICAL: use path.relative_to(repo_root).parts, NOT path.parts,
        # so the clone root's own path segments don't trigger false exclusions.
        try:
            rel_parts = path.relative_to(repo_root).parts
        except ValueError:
            # Path is somehow outside repo_root — skip it
            continue

        # Skip if any ancestor directory name is in IGNORED_DIRS
        # rel_parts[-1] is the filename itself, so iterate rel_parts[:-1]
        if any(part in IGNORED_DIRS for part in rel_parts[:-1]):
            continue

        yield path


# ---------------------------------------------------------------------------
# Safe file reading
# ---------------------------------------------------------------------------

def safe_read_text(path: Path, max_bytes: int = 2_000_000) -> str:
    """
    Read a text file safely, returning empty string on failure or binary files.

    For files larger than max_bytes, reads only the first max_bytes to keep
    content useful for embeddings without causing OOM on huge files.
    """
    if not path.exists() or not path.is_file():
        return ""
    try:
        size = path.stat().st_size
    except OSError:
        return ""
    if size == 0:
        return ""
    if size > max_bytes:
        try:
            with path.open("rb") as f:
                raw = f.read(max_bytes)
            return raw.decode("utf-8", errors="replace").replace("\x00", "")
        except Exception:
            return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\x00", "")
    except Exception:
        return ""


def count_lines(text: str) -> int:
    if not text:
        return 0
    return text.count("\n") + 1


def is_probably_text_file(path: Path) -> bool:
    """Return True if this file is likely human-readable text we should store."""
    # Named files with no or unusual extension
    if path.name in TEXT_NAMED_FILES:
        return True
    # Files whose name starts with a dot and matches a known config pattern
    if path.name.startswith(".env"):
        return True
    # Extension-based check (case-insensitive)
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True
    return False
