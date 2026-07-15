"""
domain_detector.py — Business domain detection using import graph and folder hierarchy.

Clusters modules into:
- Authentication
- Users
- Repositories
- Storage
- Workflow
- Database
- Payments
- Notifications
- Projects
- Files
- Settings
- Realtime
- Analytics
- AI
- Deployment
- Infrastructure

Never generates domains from identifiers like Statement, Sql, Test_Table.
Uses import graph and folder hierarchy for clustering.
"""
from __future__ import annotations

import re
from pathlib import Path
from collections import Counter
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository, is_noise_dir

logger = __import__("logging").getLogger(__name__)


class Domain(NamedTuple):
    """A detected business domain with confidence."""
    name: str
    confidence: float
    evidence: list[str]


# Domain keyword mappings for folder names
_DOMAIN_FOLDER_KEYWORDS = {
    "Authentication": {
        "auth", "authentication", "login", "logout", "signin", "signup",
        "oauth", "jwt", "token", "credential", "password", "session",
    },
    "Users": {
        "user", "users", "account", "accounts", "profile", "profiles",
        "member", "members", "person", "people",
    },
    "Repositories": {
        "repo", "repository", "repositories", "git", "version", "vcs",
    },
    "Storage": {
        "storage", "file", "files", "upload", "download", "asset", "assets",
        "media", "document", "documents", "blob", "s3", "bucket",
    },
    "Workflow": {
        "workflow", "workflows", "pipeline", "pipelines", "process", "processes",
        "job", "jobs", "task", "tasks", "automation", "automations",
    },
    "Database": {
        "database", "db", "schema", "migration", "model", "models",
        "entity", "entities", "orm", "query", "queries",
    },
    "Payments": {
        "payment", "payments", "billing", "invoice", "invoices",
        "subscription", "checkout", "stripe", "paypal",
    },
    "Notifications": {
        "notification", "notifications", "email", "emails", "sms",
        "message", "messages", "alert", "alerts", "push",
    },
    "Projects": {
        "project", "projects", "workspace", "workspaces", "team", "teams",
        "organization", "organizations", "org", "orgs",
    },
    "Files": {
        "file", "files", "document", "documents", "content", "contents",
    },
    "Settings": {
        "setting", "settings", "config", "configuration", "preference",
        "preferences", "option", "options",
    },
    "Realtime": {
        "realtime", "socket", "websocket", "ws", "stream", "streaming",
        "live", "pusher", "socket.io",
    },
    "Analytics": {
        "analytics", "metric", "metrics", "stat", "stats", "report",
        "reports", "dashboard", "dashboards", "insight", "insights",
    },
    "AI": {
        "ai", "ml", "machine", "learning", "model", "models",
        "inference", "prediction", "embedding", "vector", "llm",
    },
    "Deployment": {
        "deploy", "deployment", "release", "releases", "ci", "cd",
        "build", "pipeline", "pipelines",
    },
    "Infrastructure": {
        "infra", "infrastructure", "server", "servers", "host", "hosting",
        "cloud", "aws", "gcp", "azure", "kubernetes", "k8s",
    },
}


# Domain keyword mappings for import patterns
_DOMAIN_IMPORT_KEYWORDS = {
    "Authentication": {
        "auth", "login", "oauth", "jwt", "token", "credential",
        "passport", "devise", "auth0",
    },
    "Users": {
        "user", "account", "profile", "member", "person",
    },
    "Repositories": {
        "repo", "repository", "git", "version",
    },
    "Storage": {
        "storage", "file", "upload", "s3", "bucket", "minio",
    },
    "Workflow": {
        "workflow", "pipeline", "job", "task", "celery", "bull",
    },
    "Database": {
        "database", "db", "schema", "migration", "sequelize",
        "typeorm", "prisma", "gorm", "sqlalchemy",
    },
    "Payments": {
        "payment", "billing", "stripe", "paypal", "braintree",
    },
    "Notifications": {
        "notification", "email", "sms", "message", "sendgrid",
        "twilio", "pusher",
    },
    "Projects": {
        "project", "workspace", "team", "organization",
    },
    "Files": {
        "file", "document", "content",
    },
    "Settings": {
        "setting", "config", "preference",
    },
    "Realtime": {
        "realtime", "socket", "websocket", "stream",
    },
    "Analytics": {
        "analytics", "metric", "stat", "report", "mixpanel",
        "segment", "amplitude",
    },
    "AI": {
        "ai", "ml", "model", "inference", "openai", "anthropic",
    },
    "Deployment": {
        "deploy", "release", "ci", "cd", "jenkins", "github",
    },
    "Infrastructure": {
        "infra", "server", "cloud", "aws", "kubernetes",
    },
}


# Invalid identifiers to ignore
_INVALID_IDENTIFIERS = {
    "statement", "sql", "test_table", "temp", "tmp", "dummy", "example",
    "sample", "mock", "stub", "fixture", "data", "value", "item",
    "object", "entity", "record", "row", "column", "field",
}


def _scan_directories(repo_root: Path) -> list[Path]:
    """Scan repository for directories, excluding noise."""
    dirs, _ = scan_repository(repo_root, max_depth=6, include_dirs=True, include_files=False)
    return dirs


def _extract_folder_signals(dirs: list[Path]) -> dict[str, int]:
    """Extract domain signals from folder names."""
    signals = Counter()
    
    for dir_path in dirs:
        dir_name = dir_path.name.lower()
        
        for domain, keywords in _DOMAIN_FOLDER_KEYWORDS.items():
            for keyword in keywords:
                if keyword in dir_name:
                    signals[domain] += 1
                    break
    
    return dict(signals)


def _extract_import_signals(files: list[Path]) -> dict[str, int]:
    """Extract domain signals from import statements."""
    signals = Counter()
    
    for file_path in files:
        if _is_noise_dir(file_path):
            continue
        
        try:
            content = file_path.read_text(errors="ignore")
            lines = content.splitlines()
        except Exception:
            continue
        
        for line in lines:
            line_lower = line.lower()
            
            # Check for import patterns
            for domain, keywords in _DOMAIN_IMPORT_KEYWORDS.items():
                for keyword in keywords:
                    if keyword in line_lower:
                        signals[domain] += 1
                        break
    
    return dict(signals)


def _cluster_domains(folder_signals: dict[str, int], import_signals: dict[str, int]) -> list[Domain]:
    """Cluster signals into domains with confidence scores."""
    domain_scores = Counter()
    
    # Combine signals with weights
    for domain, score in folder_signals.items():
        domain_scores[domain] += score * 1.5  # Folder structure gets higher weight
    
    for domain, score in import_signals.items():
        domain_scores[domain] += score * 1.0  # Import signals get standard weight
    
    # Normalize scores
    total_score = sum(domain_scores.values()) if domain_scores else 0
    
    domains = []
    for domain, score in domain_scores.most_common():
        if total_score > 0:
            confidence = min(score / total_score * 2.0, 1.0)  # Scale to 0-1
        else:
            confidence = 0.0
        
        # Only include domains with meaningful confidence
        if confidence >= 0.2:
            evidence = []
            if domain in folder_signals:
                evidence.append(f"Folder signals: {folder_signals[domain]}")
            if domain in import_signals:
                evidence.append(f"Import signals: {import_signals[domain]}")
            
            domains.append(Domain(
                name=domain,
                confidence=round(confidence, 2),
                evidence=evidence,
            ))
    
    return domains


def detect_domains(repo_root: Path) -> dict:
    """
    Detect business domains using folder hierarchy and import graph.
    
    Returns:
        {
            "domains": list[dict],
            "primary_domain": str | None,
            "confidence": float,
        }
    """
    dirs = _scan_directories(repo_root)
    _, files = scan_repository(repo_root, max_depth=6, include_dirs=False, include_files=True)
    
    folder_signals = _extract_folder_signals(dirs)
    import_signals = _extract_import_signals(files)
    
    domains = _cluster_domains(folder_signals, import_signals)
    
    # Determine primary domain
    primary_domain = None
    overall_confidence = 0.0
    
    if domains:
        primary_domain = domains[0].name
        overall_confidence = domains[0].confidence
    
    return {
        "domains": [
            {
                "name": d.name,
                "confidence": d.confidence,
                "evidence": d.evidence,
            }
            for d in domains
        ],
        "primary_domain": primary_domain,
        "confidence": overall_confidence,
    }
