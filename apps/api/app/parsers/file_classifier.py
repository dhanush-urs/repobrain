"""
file_classifier.py — Generic, language-agnostic file classification.

Classifies any file into a structural role (source, test, config, build, etc.)
based only on extension, filename, and path structure signals.

Key correctness rules:
  - No hardcoded repository names or languages.
  - Vendor/generated checks use RELATIVE path parts only.
  - CODE_EXTENSIONS covers all common languages including Dart, Lua, VimL,
    Elixir, Haskell, Julia, Zig, Nim — any omission causes files to be
    classified as 'unknown' and excluded from AST parsing.
"""
from __future__ import annotations

from pathlib import Path


# ---------------------------------------------------------------------------
# Extension sets — classified by structural role
# ---------------------------------------------------------------------------

DOC_EXTENSIONS: frozenset[str] = frozenset({
    ".md", ".mdx", ".txt", ".rst", ".adoc", ".asciidoc", ".org",
})

CONFIG_EXTENSIONS: frozenset[str] = frozenset({
    ".json", ".json5", ".jsonc",
    ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".env", ".properties", ".conf", ".hcl", ".tf",
})

LOCK_EXTENSIONS: frozenset[str] = frozenset({".lock", ".sum"})
LOG_EXTENSIONS: frozenset[str] = frozenset({".log"})

SCRIPT_EXTENSIONS: frozenset[str] = frozenset({
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
})

TEMPLATE_EXTENSIONS: frozenset[str] = frozenset({
    ".html", ".htm", ".xhtml",
    ".ejs", ".hbs", ".handlebars", ".pug", ".jinja", ".jinja2",
    ".njk", ".liquid", ".mustache", ".twig", ".erb",
})

STYLE_EXTENSIONS: frozenset[str] = frozenset({
    ".css", ".scss", ".sass", ".less", ".styl",
})

DATA_EXTENSIONS: frozenset[str] = frozenset({
    ".csv", ".tsv", ".sql", ".xml",
    ".graphql", ".gql", ".proto", ".prisma",
})

ASSET_EXTENSIONS: frozenset[str] = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tiff",
    ".mp4", ".mp3", ".wav", ".ogg", ".avi", ".mov",
    ".pdf", ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".zip", ".tar", ".gz", ".tgz", ".rar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".a", ".lib",
    ".pyc", ".pyo", ".class", ".jar", ".war",
})

# All source code extensions — any file with one of these extensions is a
# first-class source file regardless of which language it uses.
CODE_EXTENSIONS: frozenset[str] = frozenset({
    # Python
    ".py", ".pyw", ".pyi",
    # JavaScript / TypeScript
    ".js", ".jsx", ".mjs", ".cjs",
    ".ts", ".tsx", ".mts", ".cts",
    # Java / JVM
    ".java", ".kt", ".kts", ".scala", ".groovy",
    # C / C++
    ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".hh",
    # Systems / compiled
    ".go", ".rs", ".zig", ".nim", ".v", ".d",
    # .NET
    ".cs", ".vb", ".fs", ".fsi", ".fsx",
    # Mobile
    ".swift", ".m", ".mm",
    # Dart / Flutter
    ".dart",
    # Ruby
    ".rb", ".rake", ".gemspec",
    # PHP
    ".php",
    # Elixir / Erlang
    ".ex", ".exs", ".erl", ".hrl",
    # Haskell / OCaml / ML
    ".hs", ".lhs", ".ml", ".mli",
    # Clojure / Lisp
    ".clj", ".cljs", ".cljc", ".el", ".lisp", ".scm",
    # Julia / R
    ".jl", ".r", ".R",
    # Lua
    ".lua",
    # VimL / Neovim
    ".vim",
    # SVG (treated as source-like markup)
    ".svg",
})


# ---------------------------------------------------------------------------
# Named-file overrides
# ---------------------------------------------------------------------------

BUILD_FILES: frozenset[str] = frozenset({
    "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    "Makefile", "Jenkinsfile", "Procfile", "Caddyfile", "Vagrantfile",
    "Rakefile", "Guardfile", "Capfile", "Fastfile", "Podfile",
    "pom.xml", "build.gradle", "build.gradle.kts",
    "go.mod", "go.sum",
    "Cargo.toml", "Cargo.lock",
    "package.json", "package-lock.json",
    "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg",
    "Pipfile", "Pipfile.lock", "poetry.lock",
    "Gemfile", "Gemfile.lock", "composer.json", "composer.lock",
    "vite.config.ts", "vite.config.js",
    "next.config.ts", "next.config.js", "next.config.mjs",
    "tsconfig.json", "jsconfig.json",
    ".gitignore", ".dockerignore", ".nvmrc", ".node-version",
    "pubspec.yaml", "pubspec.lock",   # Dart / Flutter
    "mix.exs",                         # Elixir
    "stack.yaml", "cabal.project",     # Haskell
    "build.zig",                       # Zig
})

CONFIG_FILES: frozenset[str] = frozenset({
    ".env", ".env.example", ".env.local", ".env.production",
    ".env.development", ".env.test", ".env.staging",
    ".editorconfig", ".prettierrc", ".eslintrc", ".babelrc",
    ".eslintignore", ".prettierignore",
    "CODEOWNERS", "renovate.json",
    ".luarc.json", ".stylua.toml",   # Lua tooling
    "selene.toml",                   # Lua linter
})

DOC_FILES: frozenset[str] = frozenset({
    "README", "README.md", "README.rst", "README.txt",
    "CHANGELOG", "CHANGELOG.md", "CHANGES", "HISTORY",
    "LICENSE", "LICENCE", "NOTICE", "COPYING",
    "AUTHORS", "CONTRIBUTORS", "HACKING", "TODO",
})


# ---------------------------------------------------------------------------
# Classifier helpers
# ---------------------------------------------------------------------------

# Directory names that indicate vendor / generated content.
# IMPORTANT: These are matched against RELATIVE path parts only.
_VENDOR_DIRS: frozenset[str] = frozenset({
    "node_modules", "vendor", "dist", "build", "out",
    ".next", ".nuxt", ".svelte-kit", "coverage", "target",
    ".gradle", "__pycache__", ".venv", "venv", "env",
    ".dart_tool", ".pub-cache",
    "CMakeFiles",
})


_TEST_DIRS: frozenset[str] = frozenset({
    "test", "tests", "__tests__", "spec", "specs", "testing",
})

_FIXTURE_DIRS: frozenset[str] = frozenset({
    "fixture", "fixtures", "__fixtures__", "testdata", "mocks", "__mocks__",
})

_LOG_DIRS: frozenset[str] = frozenset({
    "log", "logs",
})

_DATA_ARTIFACT_DIRS: frozenset[str] = frozenset({
    "research_runs", "runs", "artifacts", "output", "outputs", "storage", "data",
})

_EXAMPLE_DIRS: frozenset[str] = frozenset({
    "example", "examples", "demo", "demos", "sample", "samples", "docs_src",
    "benchmark", "benchmarks",
})

_DOC_DIRS: frozenset[str] = frozenset({
    "doc", "docs", "documentation",
})

_NON_CODE_TEST_ASSET_EXTS: frozenset[str] = (
    DOC_EXTENSIONS | DATA_EXTENSIONS | ASSET_EXTENSIONS | TEMPLATE_EXTENSIONS | STYLE_EXTENSIONS | LOG_EXTENSIONS | frozenset({".json", ".json5", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".db", ".sqlite", ".sqlite3"})
)


def is_debug_script(path: Path) -> bool:
    """Return True for standalone debug/scratch scripts that are not production entrypoints."""
    path = Path(path) if not isinstance(path, Path) else path
    filename = path.name.lower()
    suffix = path.suffix.lower()
    if suffix not in CODE_EXTENSIONS:
        return False
    return (
        filename.startswith(("debug_", "scratch_", "tmp_", "check_"))
        or filename.endswith(("_debug.py", "_debug.js", "_debug.ts", "_scratch.py"))
        or filename in {"debug.py", "debug.go", "debug.js", "debug.ts", "scratch.py", "tmp.py"}
    )


def is_data_artifact_file(path: Path) -> bool:
    """Return True for generated run outputs, logs, or persisted data files (never executable config)."""
    path = Path(path) if not isinstance(path, Path) else path
    filename = path.name.lower()
    suffix = path.suffix.lower()
    parts = {p.lower() for p in path.parts[:-1]}
    if suffix in LOG_EXTENSIONS or (parts & _LOG_DIRS):
        return True
    if suffix in {".db", ".sqlite", ".sqlite3"}:
        return True
    if (parts & _DATA_ARTIFACT_DIRS) and (
        suffix in {".json", ".json5", ".jsonc", ".yaml", ".yml", ".csv", ".tsv", ".txt", ".log", ".db", ".sqlite", ".sqlite3", ".md", ".jsonl", ".parquet"}
    ):
        # Preserve real manifests if somehow inside data/
        if path.name not in BUILD_FILES:
            return True
    if filename.endswith(".jsonl") or filename.endswith(".out"):
        return True
    return False


def is_test_file(path: Path) -> bool:
    """Return True if this file appears to be an executable test source file."""
    path = Path(path) if not isinstance(path, Path) else path
    filename = path.name.lower()
    suffix = path.suffix.lower()
    parts = {p.lower() for p in path.parts[:-1]}

    # Exclude static fixture/mock assets, logs, and data/run outputs even when named test_*
    if suffix in _NON_CODE_TEST_ASSET_EXTS or (parts & _FIXTURE_DIRS) or (parts & _DATA_ARTIFACT_DIRS) or (parts & _LOG_DIRS):
        return False

    if filename.startswith("test_") or filename.endswith("_test.py"):
        return True
    if filename.endswith("_test.dart") or filename.endswith("_spec.dart"):
        return True
    if ".spec." in filename or ".test." in filename:
        return True
    if filename.endswith("_test.go") or filename.endswith("_test.rs"):
        return True
    if filename.endswith("test.java") or filename.endswith("tests.java"):
        return True
    if parts & _TEST_DIRS:
        return suffix in CODE_EXTENSIONS
    return False


def is_vendor_file(path: Path, repo_root: Path | None = None) -> bool:
    """
    Return True if this file lives inside a vendor / generated directory.

    Uses RELATIVE path parts when repo_root is provided, falling back to the
    full path parts (still correct if no ancestor directory name collides with
    a common word like 'build').
    """
    if repo_root is not None:
        try:
            parts = {p.lower() for p in path.relative_to(repo_root).parts[:-1]}
        except ValueError:
            parts = {p.lower() for p in path.parts[:-1]}
    else:
        parts = {p.lower() for p in path.parts[:-1]}

    if parts & _VENDOR_DIRS or "swagger-ui" in parts:
        return True

    filename = path.name.lower()
    return (
        filename.endswith((".min.js", ".min.css", ".bundle.js", "-bundle.js", "-preset.js", ".chunk.js"))
    )


def is_generated_file(path: Path) -> bool:
    """Return True if this file appears to be auto-generated."""
    filename = path.name.lower()
    generated_markers = [
        ".generated.", "_generated.", "generated_",
        ".pb.go", ".designer.cs", ".freezed.dart", ".g.dart",
        ".gr.dart",  # Dart code-gen
    ]
    if any(m in filename for m in generated_markers):
        return True
    return filename.endswith(".min.js") or filename.endswith(".min.css")


# ---------------------------------------------------------------------------
# Main classifier
# ---------------------------------------------------------------------------

def classify_file(path: Path, repo_root: Path | None = None) -> dict:
    """
    Return a classification dict for a single file.

    Args:
        path: Absolute or relative path to the file.
        repo_root: If provided, vendor-dir matching uses relative parts only.

    Returns a dict with keys:
        file_kind  — one of: source, test, build, config, script, doc,
                              markup, style, data, asset, unknown
        is_test    — bool
        is_config  — bool
        is_doc     — bool
        is_vendor  — bool
        is_generated — bool
    """
    path = Path(path) if not isinstance(path, Path) else path
    suffix = path.suffix.lower()
    filename = path.name

    test_flag = is_test_file(path)
    vendor_flag = is_vendor_file(path, repo_root)
    generated_flag = is_generated_file(path)
    is_artifact = is_data_artifact_file(path)
    is_log = suffix in LOG_EXTENSIONS or bool({p.lower() for p in path.parts[:-1]} & _LOG_DIRS)

    is_doc = (
        (
            suffix in DOC_EXTENSIONS
            or filename in DOC_FILES
            or filename.lower() in {"readme", "license", "changelog"}
        )
        and not is_log
    )
    is_config = (
        (
            suffix in CONFIG_EXTENSIONS
            or suffix in LOCK_EXTENSIONS
            or filename in CONFIG_FILES
            or filename.startswith(".env")
        )
        and not is_artifact
        and not is_log
    )

    if is_artifact or is_log:
        generated_flag = True

    # file_kind — first match wins
    if filename in BUILD_FILES:
        file_kind = "build"
    elif is_log:
        file_kind = "log"
    elif is_artifact and not is_doc:
        file_kind = "data"
    elif test_flag:
        file_kind = "test"
    elif is_doc:
        file_kind = "doc"
    elif is_config:
        file_kind = "config"
    elif suffix in SCRIPT_EXTENSIONS:
        file_kind = "script"
    elif suffix in ASSET_EXTENSIONS or suffix in {".db", ".sqlite", ".sqlite3"}:
        file_kind = "asset"
    elif suffix in TEMPLATE_EXTENSIONS:
        file_kind = "markup"
    elif suffix in STYLE_EXTENSIONS:
        file_kind = "style"
    elif suffix in DATA_EXTENSIONS:
        file_kind = "data"
    elif suffix in CODE_EXTENSIONS or filename == "Dockerfile":
        file_kind = "source"
    else:
        file_kind = "unknown"

    return {
        "file_kind": file_kind,
        "is_test": test_flag,
        "is_config": is_config,
        "is_doc": is_doc,
        "is_vendor": vendor_flag,
        "is_generated": generated_flag,
    }


def classify_source_role(path: Path | str, repo_root: Path | None = None) -> str:
    """
    Shared source purpose role across all analyzers, agents, route extractors, and entrypoints.
    Returns one of:
      production, test, debug, example, doc, generated, log, data, config, build, fixture, vendor, asset, script
    """
    p = Path(path) if not isinstance(path, Path) else path
    rel_parts = {part.lower() for part in (p.relative_to(repo_root).parts[:-1] if repo_root else p.parts[:-1])}
    info = classify_file(p, repo_root=repo_root)
    if info["is_vendor"]:
        return "vendor"
    if info["file_kind"] == "log":
        return "log"
    if info["file_kind"] == "build":
        return "build"
    if rel_parts & _FIXTURE_DIRS:
        return "fixture"
    if info["is_test"] or p.name.lower() in {"conftest.py", "pytest.ini", "vitest.config.ts", "vitest.config.js", "jest.config.js", "jest.config.ts", "playwright.config.ts"}:
        return "test"
    if rel_parts & _EXAMPLE_DIRS:
        return "example"
    if info["file_kind"] == "data" or (info["is_generated"] and info["file_kind"] in ("data", "doc")):
        return "data"
    if info["is_generated"]:
        return "generated"
    if info["is_doc"] or (rel_parts & _DOC_DIRS):
        return "doc"
    if info["file_kind"] == "config":
        return "config"
    if info["file_kind"] == "asset":
        return "asset"
    if info["file_kind"] == "script":
        return "script"
    if is_debug_script(p):
        return "debug"
    if info["file_kind"] == "source":
        return "production"
    return info["file_kind"]
