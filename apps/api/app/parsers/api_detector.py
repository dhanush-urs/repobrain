"""
api_detector.py — Framework-specific API endpoint detection.

Only detects APIs from:
- FastAPI
- Express
- Gin
- Echo
- Fiber
- Chi
- Go net/http
- Django
- Flask
- Laravel
- Spring
- NestJS
- Rails
- ASP.NET

Ignores:
- Makefiles
- Shell scripts
- Markdown
- Swagger generators
- Tests
- Documentation
- Examples
- Templates
- Generated code

Returns:
- Method
- Path
- Handler
- File
- Line
- Confidence
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository, is_noise_file

logger = __import__("logging").getLogger(__name__)


class APIEndpoint(NamedTuple):
    """A detected API endpoint with metadata."""
    method: str
    path: str
    handler: str
    file: str
    line: int
    confidence: float
    framework: str


# Supported frameworks with their patterns
_FASTAPI_PATTERNS = [
    (r'@app\.(get|post|put|delete|patch|head|options)\(["\']([^"\']+)["\']', 0.95),
    (r'@router\.(get|post|put|delete|patch|head|options)\(["\']([^"\']+)["\']', 0.95),
    (r'@api\.(get|post|put|delete|patch|head|options)\(["\']([^"\']+)["\']', 0.90),
]


_EXPRESS_PATTERNS = [
    (r'app\.(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.95),
    (r'router\.(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.95),
    (r'\.(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.85),
]


_GIN_PATTERNS = [
    (r'\.(GET|POST|PUT|DELETE|PATCH)\(["\']([^"\']+)["\']', 0.95),
    (r'router\.(GET|POST|PUT|DELETE|PATCH)\(["\']([^"\']+)["\']', 0.95),
]


_ECHO_PATTERNS = [
    (r'\.(GET|POST|PUT|DELETE|PATCH)\(["\']([^"\']+)["\']', 0.95),
    (r'router\.(GET|POST|PUT|DELETE|PATCH)\(["\']([^"\']+)["\']', 0.95),
]


_FIBER_PATTERNS = [
    (r'\.(Get|Post|Put|Delete|Patch)\(["\']([^"\']+)["\']', 0.95),
    (r'app\.Get\(["\']([^"\']+)["\']', 0.95),
]


_CHI_PATTERNS = [
    (r'\.(GET|POST|PUT|DELETE|PATCH)\(["\']([^"\']+)["\']', 0.95),
    (r'chi\.Route\(["\']([^"\']+)["\']', 0.90),
]


_GO_NETHTTP_PATTERNS = [
    (r'http\.HandleFunc\(["\']([^"\']+)["\']', 0.90),
    (r'serveMux\.Handle\(["\']([^"\']+)["\']', 0.85),
]


_DJANGO_PATTERNS = [
    (r'path\(["\']([^"\']+)["\']', 0.90),
    (r'url\(["\']([^"\']+)["\']', 0.90),
    (r're_path\(["\']([^"\']+)["\']', 0.85),
]


_FLASK_PATTERNS = [
    (r'@app\.route\(["\']([^"\']+)["\']', 0.95),
    (r'@bp\.route\(["\']([^"\']+)["\']', 0.90),
    (r'@app\.(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.95),
]


_LARAVEL_PATTERNS = [
    (r'Route::(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.95),
    (r'\$router->(get|post|put|delete|patch)\(["\']([^"\']+)["\']', 0.95),
]


_SPRING_PATTERNS = [
    (r'@GetMapping\(["\']([^"\']+)["\']', 0.95),
    (r'@PostMapping\(["\']([^"\']+)["\']', 0.95),
    (r'@PutMapping\(["\']([^"\']+)["\']', 0.95),
    (r'@DeleteMapping\(["\']([^"\']+)["\']', 0.95),
    (r'@PatchMapping\(["\']([^"\']+)["\']', 0.95),
    (r'@RequestMapping\(["\']([^"\']+)["\']', 0.90),
]


_NESTJS_PATTERNS = [
    (r'@Get\(["\']([^"\']+)["\']', 0.95),
    (r'@Post\(["\']([^"\']+)["\']', 0.95),
    (r'@Put\(["\']([^"\']+)["\']', 0.95),
    (r'@Delete\(["\']([^"\']+)["\']', 0.95),
    (r'@Patch\(["\']([^"\']+)["\']', 0.95),
]


_RAILS_PATTERNS = [
    (r'get\s+["\']([^"\']+)["\']', 0.90),
    (r'post\s+["\']([^"\']+)["\']', 0.90),
    (r'put\s+["\']([^"\']+)["\']', 0.90),
    (r'delete\s+["\']([^"\']+)["\']', 0.90),
    (r'resources\s+["\']([^"\']+)["\']', 0.85),
]


_ASPNET_PATTERNS = [
    (r'\[HttpGet\(["\']([^"\']+)["\']\]', 0.95),
    (r'\[HttpPost\(["\']([^"\']+)["\']\]', 0.95),
    (r'\[HttpPut\(["\']([^"\']+)["\']\]', 0.95),
    (r'\[HttpDelete\(["\']([^"\']+)["\']\]', 0.95),
    (r'\[HttpPatch\(["\']([^"\']+)["\']\]', 0.95),
]


_FRAMEWORK_PATTERNS = {
    "FastAPI": _FASTAPI_PATTERNS,
    "Express": _EXPRESS_PATTERNS,
    "Gin": _GIN_PATTERNS,
    "Echo": _ECHO_PATTERNS,
    "Fiber": _FIBER_PATTERNS,
    "Chi": _CHI_PATTERNS,
    "Go net/http": _GO_NETHTTP_PATTERNS,
    "Django": _DJANGO_PATTERNS,
    "Flask": _FLASK_PATTERNS,
    "Laravel": _LARAVEL_PATTERNS,
    "Spring": _SPRING_PATTERNS,
    "NestJS": _NESTJS_PATTERNS,
    "Rails": _RAILS_PATTERNS,
    "ASP.NET": _ASPNET_PATTERNS,
}


def _scan_files(repo_root: Path) -> list[Path]:
    """Scan repository for source files, excluding noise."""
    _, files = scan_repository(repo_root, max_depth=8, include_dirs=False, include_files=True)
    return files


def _extract_handler_name(content: str, line_num: int, max_lines: int = 5) -> str:
    """Extract handler function name from content around the line."""
    lines = content.splitlines()
    start = max(0, line_num - 2)
    end = min(len(lines), line_num + max_lines)
    
    for i in range(start, end):
        line = lines[i].strip()
        # Common patterns for handler functions
        match = re.search(r'def\s+(\w+)\s*\(', line)  # Python
        if match:
            return match.group(1)
        match = re.search(r'function\s+(\w+)\s*\(', line)  # JS/TS
        if match:
            return match.group(1)
        match = re.search(r'func\s+(\w+)\s*\(', line)  # Go
        if match:
            return match.group(1)
        match = re.search(r'public\s+\w+\s+(\w+)\s*\(', line)  # Java/C#
        if match:
            return match.group(1)
    
    return "unknown"


def _detect_endpoints_in_file(
    file_path: Path,
    repo_root: Path,
    framework: str,
    patterns: list[tuple[str, float]]
) -> list[APIEndpoint]:
    """Detect API endpoints in a single file for a specific framework."""
    endpoints = []
    
    try:
        content = file_path.read_text(errors="ignore")
        lines = content.splitlines()
    except Exception:
        return endpoints
    
    for pattern, confidence in patterns:
        for line_num, line in enumerate(lines, 1):
            match = re.search(pattern, line)
            if match:
                method = match.group(1).upper()
                path = match.group(2)
                
                # Validate path
                if not path or path in {"$", ".", "host", "$(SWAGGER)"}:
                    continue
                
                # Extract handler name
                handler = _extract_handler_name(content, line_num)
                
                # Get relative path
                try:
                    rel_path = str(file_path.relative_to(repo_root))
                except ValueError:
                    rel_path = str(file_path)
                
                endpoints.append(APIEndpoint(
                    method=method,
                    path=path,
                    handler=handler,
                    file=rel_path,
                    line=line_num,
                    confidence=confidence,
                    framework=framework,
                ))
    
    return endpoints


def detect_apis(repo_root: Path, detected_frameworks: list[str] = None) -> dict:
    """
    Detect API endpoints for supported frameworks only.
    
    Args:
        repo_root: Path to repository root
        detected_frameworks: List of frameworks detected by technology detector
    
    Returns:
        {
            "endpoints": list[dict],
            "frameworks_detected": list[str],
            "total_endpoints": int,
            "confidence": float,
        }
    """
    if detected_frameworks is None:
        detected_frameworks = []
    
    # Filter to supported frameworks
    supported_frameworks = [
        fw for fw in detected_frameworks
        if fw in _FRAMEWORK_PATTERNS
    ]
    
    if not supported_frameworks:
        # If no frameworks detected, try all supported frameworks
        supported_frameworks = list(_FRAMEWORK_PATTERNS.keys())
    
    all_files = _scan_files(repo_root)
    all_endpoints = []
    frameworks_found = set()
    
    for framework in supported_frameworks:
        patterns = _FRAMEWORK_PATTERNS.get(framework, [])
        if not patterns:
            continue
        
        for file_path in all_files:
            # Filter files by extension for each framework
            ext = file_path.suffix.lower()
            
            # Framework-specific file filters
            if framework in {"FastAPI", "Flask", "Django"} and ext != ".py":
                continue
            if framework in {"Express", "NestJS"} and ext not in {".js", ".ts", ".jsx", ".tsx"}:
                continue
            if framework in {"Gin", "Echo", "Fiber", "Chi", "Go net/http"} and ext != ".go":
                continue
            if framework == "Spring" and ext != ".java":
                continue
            if framework == "Laravel" and ext != ".php":
                continue
            if framework == "Rails" and ext != ".rb":
                continue
            if framework == "ASP.NET" and ext not in {".cs", ".vb"}:
                continue
            
            endpoints = _detect_endpoints_in_file(file_path, repo_root, framework, patterns)
            if endpoints:
                all_endpoints.extend(endpoints)
                frameworks_found.add(framework)
    
    # Deduplicate endpoints
    seen = set()
    unique_endpoints = []
    for endpoint in all_endpoints:
        key = (endpoint.method, endpoint.path, endpoint.file, endpoint.line)
        if key not in seen:
            seen.add(key)
            unique_endpoints.append(endpoint)
    
    # Calculate overall confidence
    overall_confidence = 0.0
    if unique_endpoints:
        overall_confidence = sum(e.confidence for e in unique_endpoints) / len(unique_endpoints)
    
    return {
        "endpoints": [
            {
                "method": e.method,
                "path": e.path,
                "handler": e.handler,
                "file": e.file,
                "line": e.line,
                "confidence": e.confidence,
                "framework": e.framework,
            }
            for e in unique_endpoints
        ],
        "frameworks_detected": sorted(frameworks_found),
        "total_endpoints": len(unique_endpoints),
        "confidence": round(overall_confidence, 2),
    }
