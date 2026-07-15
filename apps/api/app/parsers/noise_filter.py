"""
noise_filter.py — Centralized noise filtering for repository analysis.

Excludes:
- tests/
- docs/
- examples/
- scripts/
- fixtures/
- vendor/
- node_modules/
- dist/
- coverage/
- generated/
- mock/
- benchmark/
- Makefiles
- CI configs
- Swagger generators

Unless user explicitly asks.
"""
from __future__ import annotations

from pathlib import Path
from typing import Set


# Standard noise directories to exclude
_IGNORED_DIRS: Set[str] = {
    "node_modules", ".git", "venv", ".venv", "dist", "build", ".next",
    "__pycache__", "docs", "documentation", "examples", "samples", "demo",
    "fixtures", "tests", "vendor", "generated", "coverage", "assets",
    "static", "public", "website", "notebooks", "mock", "benchmark",
    "swagger", "openapi", "api-docs", ".gradle", "target", "out",
    ".dart_tool", ".pub-cache", "CMakeFiles",
}


# Noise file patterns to exclude
_IGNORED_FILE_PATTERNS: Set[str] = {
    "Makefile", "makefile",
    ".sh", ".bash", ".zsh", ".fish", ".ps1", ".bat", ".cmd",
    ".md", ".rst", ".txt",
    "swagger", "openapi",
    "test_", "_test.", "_spec.", ".spec.",
    "example", "sample", "demo",
    ".generated.", "_generated.", "generated_",
    ".min.js", ".min.css",
}


# Lock files to exclude
_LOCK_FILES: Set[str] = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb",
    "go.sum", "Cargo.lock", "poetry.lock", "Pipfile.lock",
    "composer.lock", "pubspec.lock",
}


# CI/CD configuration files to exclude
_CI_CONFIG_FILES: Set[str] = {
    ".github", ".gitlab-ci.yml", ".travis.yml", "jenkinsfile",
    "circleci", "azure-pipelines", "bitbucket-pipelines",
}


def is_noise_dir(path: Path) -> bool:
    """
    Check if a directory should be excluded as noise.
    
    Args:
        path: Path to check
    
    Returns:
        True if directory is noise, False otherwise
    """
    for part in path.parts:
        if part.lower() in _IGNORED_DIRS:
            return True
    return False


def is_noise_file(path: Path) -> bool:
    """
    Check if a file should be excluded as noise.
    
    Args:
        path: Path to check
    
    Returns:
        True if file is noise, False otherwise
    """
    path_str = str(path).lower()
    filename = path.name.lower()
    
    # Check directory
    if is_noise_dir(path):
        return True
    
    # Check file patterns
    for pattern in _IGNORED_FILE_PATTERNS:
        if pattern in path_str:
            return True
    
    # Check lock files
    if filename in {f.lower() for f in _LOCK_FILES}:
        return True
    
    # Check CI config files
    for ci_pattern in _CI_CONFIG_FILES:
        if ci_pattern in filename:
            return True
    
    return False


def filter_paths(paths: list[Path]) -> list[Path]:
    """
    Filter a list of paths to remove noise.
    
    Args:
        paths: List of paths to filter
    
    Returns:
        Filtered list of paths excluding noise
    """
    return [p for p in paths if not is_noise_file(p)]


def scan_repository(
    repo_root: Path,
    max_depth: int = 6,
    include_files: bool = True,
    include_dirs: bool = True
) -> tuple[list[Path], list[Path]]:
    """
    Scan repository for directories and files, excluding noise.
    
    Args:
        repo_root: Path to repository root
        max_depth: Maximum depth to scan
        include_files: Whether to include files
        include_dirs: Whether to include directories
    
    Returns:
        Tuple of (directories, files)
    """
    dirs = []
    files = []
    
    if not repo_root.exists():
        return dirs, files

    def _walk(current_path: Path, depth: int):
        if depth > max_depth:
            return
        try:
            for p in current_path.iterdir():
                if p.name.lower() in _IGNORED_DIRS:
                    continue
                if p.is_dir():
                    if include_dirs:
                        dirs.append(p)
                    _walk(p, depth + 1)
                elif p.is_file() and include_files:
                    if not is_noise_file(p):
                        files.append(p)
        except Exception:
            pass

    _walk(repo_root, 1)
    return dirs, files


def get_source_files(repo_root: Path, max_depth: int = 6) -> list[Path]:
    """
    Get only source code files, excluding all noise.
    
    Args:
        repo_root: Path to repository root
        max_depth: Maximum depth to scan
    
    Returns:
        List of source file paths
    """
    _, files = scan_repository(repo_root, max_depth, include_dirs=False, include_files=True)
    
    # Further filter to only source files (common extensions)
    source_extensions = {
        ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java",
        ".php", ".rb", ".cs", ".cpp", ".c", ".h", ".swift", ".dart",
    }
    
    return [f for f in files if f.suffix.lower() in source_extensions]
