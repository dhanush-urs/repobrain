"""
language_detector.py — Generic, language-agnostic file language detection.

Maps file extensions to canonical language names. No hardcoded repo logic.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from app.utils.file_utils import iter_repo_files


# ---------------------------------------------------------------------------
# Extension → language name map
# ---------------------------------------------------------------------------
# Comprehensive mapping covering all common programming languages.
# Extensions are lowercased. If an extension appears in multiple dialects,
# choose the most commonly expected display name.

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    # Python
    ".py": "Python", ".pyw": "Python", ".pyi": "Python",
    # JavaScript / TypeScript
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
    # Java / JVM
    ".java": "Java",
    ".kt": "Kotlin", ".kts": "Kotlin",
    ".scala": "Scala",
    ".groovy": "Groovy",
    # C / C++
    ".c": "C", ".h": "C",
    ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++", ".hxx": "C++", ".hh": "C++",
    # Go
    ".go": "Go",
    # Rust
    ".rs": "Rust",
    # Zig
    ".zig": "Zig",
    # Nim
    ".nim": "Nim",
    # V
    ".v": "V",
    # D
    ".d": "D",
    # .NET
    ".cs": "C#",
    ".vb": "VB.NET",
    ".fs": "F#", ".fsi": "F#", ".fsx": "F#",
    # Mobile
    ".swift": "Swift",
    ".m": "Objective-C", ".mm": "Objective-C++",
    # Dart / Flutter
    ".dart": "Dart",
    # Ruby
    ".rb": "Ruby", ".rake": "Ruby", ".gemspec": "Ruby",
    # PHP
    ".php": "PHP",
    # Elixir / Erlang
    ".ex": "Elixir", ".exs": "Elixir",
    ".erl": "Erlang", ".hrl": "Erlang",
    # Haskell
    ".hs": "Haskell", ".lhs": "Haskell",
    # OCaml / ML
    ".ml": "OCaml", ".mli": "OCaml",
    # Clojure
    ".clj": "Clojure", ".cljs": "ClojureScript", ".cljc": "Clojure",
    # Lisp / Scheme
    ".el": "Emacs Lisp", ".lisp": "Lisp", ".scm": "Scheme",
    # Julia
    ".jl": "Julia",
    # R
    ".r": "R", ".R": "R",
    # Lua
    ".lua": "Lua",
    # VimL / Neovim
    ".vim": "VimL",
    # Shell
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".fish": "Shell",
    ".ps1": "PowerShell", ".bat": "Batch",
    # Web
    ".html": "HTML", ".htm": "HTML", ".xhtml": "HTML",
    ".css": "CSS", ".scss": "CSS", ".sass": "CSS", ".less": "CSS",
    # Data / config
    ".sql": "SQL",
    ".xml": "XML",
    ".graphql": "GraphQL", ".gql": "GraphQL",
    ".proto": "Protobuf",
    # Docs
    ".md": "Markdown", ".mdx": "Markdown",
    ".rst": "reStructuredText",
    # SVG
    ".svg": "SVG",
}

# Named files without extensions that have a known language
NAMED_FILE_LANGUAGE_MAP: dict[str, str] = {
    "Dockerfile":   "Dockerfile",
    "Makefile":     "Makefile",
    "Gemfile":      "Ruby",
    "Rakefile":     "Ruby",
    "Capfile":      "Ruby",
    "Guardfile":    "Ruby",
    "Fastfile":     "Ruby",
    "Podfile":      "Ruby",
    "Vagrantfile":  "Ruby",
}


def detect_file_language(path: Path) -> str | None:
    """Return the canonical language name for a file, or None if unknown."""
    if path.name in NAMED_FILE_LANGUAGE_MAP:
        return NAMED_FILE_LANGUAGE_MAP[path.name]
    return EXTENSION_LANGUAGE_MAP.get(path.suffix.lower())


def detect_languages(repo_root: Path) -> dict:
    """
    Detect language distribution across all source files in a repository.

    Returns:
        primary_language   — the language with the highest weighted score
        language_counts    — {language: file_count} filtered by significance
        total_detected_code_files — total files with a recognized language
    """
    counter: Counter[str] = Counter()
    weighted_scores: Counter[str] = Counter()

    for path in iter_repo_files(repo_root):
        if not path.is_file():
            continue

        language = detect_file_language(path)
        if not language:
            continue

        counter[language] += 1

        # Base weight for volume
        weight = 1.0

        # Boost likely entrypoints
        if path.name in {
            "main.py", "app.py",
            "index.js", "index.ts",
            "main.go", "main.rs",
            "main.dart", "lib/main.dart",
            "init.lua",       # Neovim config
            "init.vim",
        }:
            weight += 50.0

        # Lower priority for ancillary paths
        try:
            path_str = str(path.relative_to(repo_root)).lower()
        except ValueError:
            path_str = str(path).lower()
        if any(x in path_str for x in {
            "/docs/", "/tests/", "/test/", "/examples/", "/example/",
            "/fixtures/", "/generated/", "/vendor/",
        }):
            weight *= 0.1

        weighted_scores[language] += weight

    total = sum(counter.values())
    primary_language: str | None = None
    if weighted_scores:
        primary_language = weighted_scores.most_common(1)[0][0]

    # Suppress incidental languages: must be ≥2% of weighted score to surface
    total_score = sum(weighted_scores.values())
    filtered_counts: dict[str, int] = {}
    for lang, count in counter.items():
        score = weighted_scores.get(lang, 0)
        if total_score > 0 and (score / total_score) >= 0.02:
            filtered_counts[lang] = count
        elif total < 100:
            # For very small repos, show everything
            filtered_counts[lang] = count

    return {
        "primary_language": primary_language,
        "language_counts": filtered_counts,
        "total_detected_code_files": total,
    }
