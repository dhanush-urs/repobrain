"""
validation_layer.py — Validation layer to reject hallucinations.

Validates before final output:
- Every API exists
- Every environment variable exists
- Every framework exists
- Every language exists
- Every service exists
- Every table exists

Rejects hallucinations by checking against actual file evidence.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from app.parsers.noise_filter import scan_repository

logger = __import__("logging").getLogger(__name__)


class ValidationResult(NamedTuple):
    """Result of a validation check."""
    is_valid: bool
    confidence: float
    evidence: str
    errors: list[str]


def _scan_files(repo_root: Path) -> list[Path]:
    """Scan repository for files."""
    _, files = scan_repository(repo_root, max_depth=8, include_dirs=False, include_files=True)
    return files


def validate_apis(repo_root: Path, detected_apis: list[dict]) -> ValidationResult:
    """Validate that detected APIs actually exist in the codebase."""
    if not detected_apis:
        return ValidationResult(True, 1.0, "No APIs to validate", [])
    
    files = _scan_files(repo_root)
    file_map = {str(f.relative_to(repo_root)): f for f in files}
    
    errors = []
    valid_count = 0
    
    for api in detected_apis:
        api_file = api.get("file", "")
        api_line = api.get("line", 0)
        api_path = api.get("path", "")
        
        # Check if file exists
        if api_file not in file_map:
            errors.append(f"API file not found: {api_file}")
            continue
        
        # Check if path is valid
        if not api_path or api_path in {"$", ".", "host", "$(SWAGGER)"}:
            errors.append(f"Invalid API path: {api_path}")
            continue
        
        # Check if line number is reasonable
        if api_line <= 0 or api_line > 10000:
            errors.append(f"Invalid line number for API: {api_file}:{api_line}")
            continue
        
        # Try to read the file and verify the API exists at the line
        try:
            content = file_map[api_file].read_text(errors="ignore")
            lines = content.splitlines()
            
            if 0 <= api_line - 1 < len(lines):
                line = lines[api_line - 1].lower()
                # Check for common API patterns
                has_api_pattern = any(
                    pattern in line
                    for pattern in ["get", "post", "put", "delete", "patch", "route", "handler"]
                )
                if has_api_pattern:
                    valid_count += 1
                else:
                    errors.append(f"No API pattern found at {api_file}:{api_line}")
            else:
                errors.append(f"Line {api_line} out of range in {api_file}")
        except Exception as e:
            errors.append(f"Failed to read {api_file}: {e}")
    
    confidence = valid_count / len(detected_apis) if detected_apis else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Validated {valid_count}/{len(detected_apis)} APIs",
        errors=errors,
    )


def validate_environment_variables(repo_root: Path, detected_env_vars: list[str]) -> ValidationResult:
    """Validate that detected environment variables actually exist."""
    if not detected_env_vars:
        return ValidationResult(True, 1.0, "No environment variables to validate", [])
    
    files = _scan_files(repo_root)
    
    errors = []
    found_count = 0
    
    # Common env file patterns
    env_patterns = [
        r"\.env",
        r"\.env\.",
        r"environment",
        r"config",
    ]
    
    env_files = [
        f for f in files
        if any(pattern in f.name.lower() for pattern in [".env", "environment", "config"])
    ]
    
    for env_var in detected_env_vars:
        var_found = False
        
        for env_file in env_files:
            try:
                content = env_file.read_text(errors="ignore")
                if env_var.upper() in content.upper():
                    var_found = True
                    break
            except Exception:
                continue
        
        if var_found:
            found_count += 1
        else:
            errors.append(f"Environment variable not found: {env_var}")
    
    confidence = found_count / len(detected_env_vars) if detected_env_vars else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Found {found_count}/{len(detected_env_vars)} environment variables",
        errors=errors,
    )


def validate_frameworks(repo_root: Path, detected_frameworks: list[str]) -> ValidationResult:
    """Validate that detected frameworks actually exist in manifests."""
    if not detected_frameworks:
        return ValidationResult(True, 1.0, "No frameworks to validate", [])
    
    files = _scan_files(repo_root)
    file_map = {f.name: f for f in files}
    
    errors = []
    found_count = 0
    
    # Check manifests
    manifest_files = ["package.json", "requirements.txt", "pyproject.toml", "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "composer.json"]
    
    for framework in detected_frameworks:
        framework_found = False
        
        for manifest_name in manifest_files:
            if manifest_name in file_map:
                try:
                    content = file_map[manifest_name].read_text(errors="ignore").lower()
                    if framework.lower() in content:
                        framework_found = True
                        break
                except Exception:
                    continue
        
        if framework_found:
            found_count += 1
        else:
            errors.append(f"Framework not found in manifests: {framework}")
    
    confidence = found_count / len(detected_frameworks) if detected_frameworks else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Found {found_count}/{len(detected_frameworks)} frameworks in manifests",
        errors=errors,
    )


def validate_languages(repo_root: Path, detected_languages: list[str]) -> ValidationResult:
    """Validate that detected languages actually exist in the codebase."""
    if not detected_languages:
        return ValidationResult(True, 1.0, "No languages to validate", [])
    
    files = _scan_files(repo_root)
    
    # Language to extension mapping
    lang_extensions = {
        "Python": [".py", ".pyw"],
        "JavaScript": [".js", ".jsx"],
        "TypeScript": [".ts", ".tsx"],
        "Go": [".go"],
        "Rust": [".rs"],
        "Java": [".java"],
        "PHP": [".php"],
        "Ruby": [".rb"],
        "C#": [".cs"],
        "C++": [".cpp", ".cc", ".cxx"],
    }
    
    errors = []
    found_count = 0
    
    for language in detected_languages:
        extensions = lang_extensions.get(language, [])
        language_found = False
        
        for file_path in files:
            if file_path.suffix.lower() in extensions:
                language_found = True
                break
        
        if language_found:
            found_count += 1
        else:
            errors.append(f"No files found for language: {language}")
    
    confidence = found_count / len(detected_languages) if detected_languages else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Found files for {found_count}/{len(detected_languages)} languages",
        errors=errors,
    )


def validate_services(repo_root: Path, detected_services: list[str]) -> ValidationResult:
    """Validate that detected services actually exist in the codebase."""
    if not detected_services:
        return ValidationResult(True, 1.0, "No services to validate", [])
    
    files = _scan_files(repo_root)
    
    errors = []
    found_count = 0
    
    for service in detected_services:
        service_found = False
        
        # Check for service in file names or directory names
        service_lower = service.lower()
        for file_path in files:
            if service_lower in file_path.name.lower():
                service_found = True
                break
        
        # Check in directory names
        if not service_found:
            for file_path in files:
                for part in file_path.parts:
                    if service_lower in part.lower():
                        service_found = True
                        break
                if service_found:
                    break
        
        if service_found:
            found_count += 1
        else:
            errors.append(f"Service not found in codebase: {service}")
    
    confidence = found_count / len(detected_services) if detected_services else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Found {found_count}/{len(detected_services)} services",
        errors=errors,
    )


def validate_tables(repo_root: Path, detected_tables: list[str]) -> ValidationResult:
    """Validate that detected database tables actually exist."""
    if not detected_tables:
        return ValidationResult(True, 1.0, "No tables to validate", [])
    
    files = _scan_files(repo_root)
    
    errors = []
    found_count = 0
    
    # Check for table definitions in common locations
    table_patterns = [
        "model", "schema", "migration", "entity", "table",
    ]
    
    for table in detected_tables:
        table_found = False
        table_lower = table.lower()
        
        for file_path in files:
            # Check file name
            if any(pattern in file_path.name.lower() for pattern in table_patterns):
                try:
                    content = file_path.read_text(errors="ignore").lower()
                    if table_lower in content:
                        table_found = True
                        break
                except Exception:
                    continue
        
        if table_found:
            found_count += 1
        else:
            errors.append(f"Table not found in schemas: {table}")
    
    confidence = found_count / len(detected_tables) if detected_tables else 0.0
    is_valid = confidence >= 0.8
    
    return ValidationResult(
        is_valid=is_valid,
        confidence=round(confidence, 2),
        evidence=f"Found {found_count}/{len(detected_tables)} tables",
        errors=errors,
    )


def validate_intelligence(repo_root: Path, intelligence: dict) -> dict:
    """
    Validate all aspects of repository intelligence.
    
    Returns:
        {
            "is_valid": bool,
            "overall_confidence": float,
            "validations": dict,
            "errors": list[str],
        }
    """
    validations = {}
    all_errors = []
    
    # Validate APIs
    apis = intelligence.get("api_endpoints", [])
    api_validation = validate_apis(repo_root, apis)
    validations["apis"] = {
        "is_valid": api_validation.is_valid,
        "confidence": api_validation.confidence,
        "evidence": api_validation.evidence,
        "errors": api_validation.errors,
    }
    all_errors.extend(api_validation.errors)
    
    # Validate environment variables
    env_vars = intelligence.get("environment_variables", [])
    env_validation = validate_environment_variables(repo_root, env_vars)
    validations["environment_variables"] = {
        "is_valid": env_validation.is_valid,
        "confidence": env_validation.confidence,
        "evidence": env_validation.evidence,
        "errors": env_validation.errors,
    }
    all_errors.extend(env_validation.errors)
    
    # Validate frameworks
    frameworks = intelligence.get("frameworks", [])
    framework_validation = validate_frameworks(repo_root, frameworks)
    validations["frameworks"] = {
        "is_valid": framework_validation.is_valid,
        "confidence": framework_validation.confidence,
        "evidence": framework_validation.evidence,
        "errors": framework_validation.errors,
    }
    all_errors.extend(framework_validation.errors)
    
    # Validate languages
    languages = intelligence.get("languages", [])
    language_validation = validate_languages(repo_root, languages)
    validations["languages"] = {
        "is_valid": language_validation.is_valid,
        "confidence": language_validation.confidence,
        "evidence": language_validation.evidence,
        "errors": language_validation.errors,
    }
    all_errors.extend(language_validation.errors)
    
    # Validate services
    services = intelligence.get("services", [])
    service_validation = validate_services(repo_root, services)
    validations["services"] = {
        "is_valid": service_validation.is_valid,
        "confidence": service_validation.confidence,
        "evidence": service_validation.evidence,
        "errors": service_validation.errors,
    }
    all_errors.extend(service_validation.errors)
    
    # Validate tables
    tables = intelligence.get("database_tables", [])
    table_validation = validate_tables(repo_root, tables)
    validations["tables"] = {
        "is_valid": table_validation.is_valid,
        "confidence": table_validation.confidence,
        "evidence": table_validation.evidence,
        "errors": table_validation.errors,
    }
    all_errors.extend(table_validation.errors)
    
    # Calculate overall confidence
    confidences = [
        v["confidence"] for v in validations.values() if v["confidence"] > 0
    ]
    overall_confidence = sum(confidences) / len(confidences) if confidences else 0.0
    
    # Overall validity
    is_valid = all(v["is_valid"] for v in validations.values())
    
    return {
        "is_valid": is_valid,
        "overall_confidence": round(overall_confidence, 2),
        "validations": validations,
        "errors": all_errors,
    }
