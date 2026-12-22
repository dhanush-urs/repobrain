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

_NON_CODE_TEST_ASSET_EXTS: frozenset[str] = (
    DOC_EXTENSIONS | DATA_EXTENSIONS | ASSET_EXTENSIONS | TEMPLATE_EXTENSIONS | STYLE_EXTENSIONS | frozenset({".json", ".json5", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg"})
)


def is_test_file(path: Path) -> bool:
    """Return True if this file appears to be an executable test source file."""
    filename = path.name.lower()
    suffix = path.suffix.lower()
    parts = {p.lower() for p in path.parts[:-1]}

    # Exclude static fixture/mock assets even when located inside test/
    if suffix in _NON_CODE_TEST_ASSET_EXTS or (parts & _FIXTURE_DIRS):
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

    if parts & _VENDOR_DIRS:
        return True

    filename = path.name.lower()
    return filename.endswith(".min.js") or filename.endswith(".min.css")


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
    suffix = path.suffix.lower()
    filename = path.name

    test_flag = is_test_file(path)
    vendor_flag = is_vendor_file(path, repo_root)
    generated_flag = is_generated_file(path)

    is_doc = (
        suffix in DOC_EXTENSIONS
        or filename in DOC_FILES
        or filename.lower() in {"readme", "license", "changelog"}
    )
    is_config = (
        suffix in CONFIG_EXTENSIONS
        or suffix in LOCK_EXTENSIONS
        or filename in CONFIG_FILES
        or filename.startswith(".env")
    )

    # file_kind — first match wins
    if filename in BUILD_FILES:
        file_kind = "build"
    elif test_flag:
        file_kind = "test"
    elif is_doc:
        file_kind = "doc"
    elif is_config:
        file_kind = "config"
    elif suffix in SCRIPT_EXTENSIONS:
        file_kind = "script"
    elif suffix in ASSET_EXTENSIONS:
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
