"""
Resource limits configuration and enforcement.

Protects indexing operations from excessive resource consumption by enforcing
limits on repository size, file size, symbol count, and embedding chunks.
"""
import os
from typing import Optional
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class ResourceLimits:
    """Resource limit configuration."""
    
    # Maximum repository size (in bytes)
    MAX_REPO_SIZE = 500 * 1024 * 1024  # 500 MB
    
    # Maximum file size (in bytes)
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
    
    # Maximum symbol count per repository
    MAX_SYMBOLS = 100_000
    
    # Maximum embedding chunks per repository
    MAX_EMBEDDING_CHUNKS = 50_000
    
    # Maximum graph nodes
    MAX_GRAPH_NODES = 10_000
    
    # Maximum graph edges
    MAX_GRAPH_EDGES = 100_000
    
    # Directories to automatically ignore
    IGNORED_DIRECTORIES = {
        "node_modules",
        "vendor",
        "dist",
        "build",
        ".cache",
        "target",
        "bin",
        "obj",
        "__pycache__",
        ".git",
        ".idea",
        ".vscode",
        "venv",
        "env",
        ".env",
        "node_modules",
        "bower_components",
        ".next",
        ".nuxt",
        "coverage",
        ".pytest_cache",
        ".mypy_cache",
    }
    
    # Binary file extensions to skip
    BINARY_EXTENSIONS = {
        ".exe", ".dll", ".so", ".dylib", ".a", ".lib",
        ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".ico", ".webp",
        ".mp3", ".mp4", ".avi", ".mov", ".wav", ".flac",
        ".zip", ".tar", ".gz", ".bz2", ".rar", ".7z",
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".class", ".jar", ".war", ".ear",
        ".pyc", ".pyo",
        ".o", ".obj",
        ".bin", ".dat",
    }
    
    # Large file extensions to skip (archives, media, etc.)
    LARGE_FILE_EXTENSIONS = {
        ".tar", ".gz", ".bz2", ".zip", ".rar", ".7z",
        ".mp4", ".avi", ".mov", ".mkv", ".flv",
        ".mp3", ".flac", ".wav", ".ogg",
        ".iso", ".dmg", ".img",
    }


def check_repository_size(repo_path: Path) -> tuple[bool, Optional[str]]:
    """
    Check if repository size exceeds limits.
    
    Returns (within_limits, error_message)
    """
    try:
        total_size = 0
        
        for root, dirs, files in os.walk(repo_path):
            # Skip ignored directories
            dirs[:] = [d for d in dirs if d not in ResourceLimits.IGNORED_DIRECTORIES]
            
            for file in files:
                file_path = Path(root) / file
                
                # Skip binary files
                if file_path.suffix.lower() in ResourceLimits.BINARY_EXTENSIONS:
                    continue
                
                try:
                    file_size = file_path.stat().st_size
                    total_size += file_size
                    
                    # Early exit if already over limit
                    if total_size > ResourceLimits.MAX_REPO_SIZE:
                        return False, f"Repository size exceeds limit ({ResourceLimits.MAX_REPO_SIZE / 1024 / 1024} MB)"
                    
                except (OSError, IOError):
                    continue
        
        return True, None
        
    except Exception as e:
        logger.error(f"Repository size check failed: {e}")
        return False, f"Failed to check repository size: {str(e)}"


def check_file_size(file_path: Path) -> tuple[bool, Optional[str]]:
    """
    Check if file size exceeds limits.
    
    Returns (within_limits, error_message)
    """
    try:
        file_size = file_path.stat().st_size
        
        if file_size > ResourceLimits.MAX_FILE_SIZE:
            return False, f"File size exceeds limit ({ResourceLimits.MAX_FILE_SIZE / 1024 / 1024} MB)"
        
        return True, None
        
    except (OSError, IOError) as e:
        logger.error(f"File size check failed for {file_path}: {e}")
        return False, f"Failed to check file size: {str(e)}"


def should_ignore_file(file_path: Path) -> bool:
    """Determine if a file should be ignored during indexing."""
    # Check if in ignored directory
    parts = file_path.parts
    for part in parts:
        if part in ResourceLimits.IGNORED_DIRECTORIES:
            return True
    
    # Check binary extensions
    if file_path.suffix.lower() in ResourceLimits.BINARY_EXTENSIONS:
        return True
    
    # Check large file extensions
    if file_path.suffix.lower() in ResourceLimits.LARGE_FILE_EXTENSIONS:
        return True
    
    # Check hidden files (except .gitignore, .env.example, etc.)
    if file_path.name.startswith(".") and file_path.name not in {
        ".gitignore", ".env.example", ".dockerignore", ".gitattributes",
        ".editorconfig", ".eslintrc", ".prettierrc", ".babelrc"
    }:
        return True
    
    return False


def check_symbol_count(symbol_count: int) -> tuple[bool, Optional[str]]:
    """
    Check if symbol count exceeds limits.
    
    Returns (within_limits, error_message)
    """
    if symbol_count > ResourceLimits.MAX_SYMBOLS:
        return False, f"Symbol count exceeds limit ({ResourceLimits.MAX_SYMBOLS})"
    
    return True, None


def check_embedding_chunk_count(chunk_count: int) -> tuple[bool, Optional[str]]:
    """
    Check if embedding chunk count exceeds limits.
    
    Returns (within_limits, error_message)
    """
    if chunk_count > ResourceLimits.MAX_EMBEDDING_CHUNKS:
        return False, f"Embedding chunk count exceeds limit ({ResourceLimits.MAX_EMBEDDING_CHUNKS})"
    
    return True, None


def check_graph_metrics(node_count: int, edge_count: int) -> tuple[bool, Optional[str]]:
    """
    Check if graph metrics exceed limits.
    
    Returns (within_limits, error_message)
    """
    if node_count > ResourceLimits.MAX_GRAPH_NODES:
        return False, f"Graph node count exceeds limit ({ResourceLimits.MAX_GRAPH_NODES})"
    
    if edge_count > ResourceLimits.MAX_GRAPH_EDGES:
        return False, f"Graph edge count exceeds limit ({ResourceLimits.MAX_GRAPH_EDGES})"
    
    return True, None


def get_resource_limit_summary() -> dict:
    """Get summary of configured resource limits."""
    return {
        "max_repo_size_mb": ResourceLimits.MAX_REPO_SIZE / 1024 / 1024,
        "max_file_size_mb": ResourceLimits.MAX_FILE_SIZE / 1024 / 1024,
        "max_symbols": ResourceLimits.MAX_SYMBOLS,
        "max_embedding_chunks": ResourceLimits.MAX_EMBEDDING_CHUNKS,
        "max_graph_nodes": ResourceLimits.MAX_GRAPH_NODES,
        "max_graph_edges": ResourceLimits.MAX_GRAPH_EDGES,
        "ignored_directories": sorted(ResourceLimits.IGNORED_DIRECTORIES),
        "binary_extensions_count": len(ResourceLimits.BINARY_EXTENSIONS),
    }
