import os

BASE_DIR = "apps/api/app/repo_intelligence"

files = {}

files["__init__.py"] = """\
# repo_intelligence module
"""

files["source_roles.py"] = """\
from enum import Enum

class SourceRole(str, Enum):
    PRODUCTION_SOURCE = "PRODUCTION_SOURCE"
    TEST = "TEST"
    EXAMPLE = "EXAMPLE"
    FIXTURE = "FIXTURE"
    DOCUMENTATION = "DOCUMENTATION"
    CONFIGURATION = "CONFIGURATION"
    BUILD = "BUILD"
    CI = "CI"
    RUNTIME_ENTRYPOINT = "RUNTIME_ENTRYPOINT"
    GENERATED = "GENERATED"
    VENDOR = "VENDOR"
    UNKNOWN = "UNKNOWN"

def determine_source_role(path: str, is_generated: bool = False, is_vendor: bool = False) -> SourceRole:
    if is_generated: return SourceRole.GENERATED
    if is_vendor: return SourceRole.VENDOR
    
    p = (path or "").lower()
    
    if any(p.startswith(prefix) for prefix in [".github/", ".gitlab/", ".circleci/"]) or "jenkinsfile" in p:
        return SourceRole.CI
        
    if "test" in p or "spec" in p:
        if "fixture" in p or "mock" in p or "stub" in p:
            return SourceRole.FIXTURE
        return SourceRole.TEST
        
    if "example" in p or "demo" in p:
        return SourceRole.EXAMPLE
        
    if p.endswith((".md", ".rst", ".txt")) or "doc" in p or "readme" in p:
        return SourceRole.DOCUMENTATION
        
    if p.endswith(("package.json", "go.mod", "cargo.toml", "pom.xml", "build.gradle", "requirements.txt", "pyproject.toml", "setup.py", "webpack.config.js", "vite.config.ts")):
        return SourceRole.BUILD
        
    if p.endswith((".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".config", ".properties", ".env")):
        return SourceRole.CONFIGURATION
        
    entrypoints = {"main.py", "app.py", "index.js", "index.ts", "main.go", "cmd/main.go", "manage.py", "program.cs", "program.java", "main.rs", "src/main.rs", "bin/main.rs", "wsgi.py", "asgi.py"}
    if any(p.endswith(e) for e in entrypoints):
        return SourceRole.RUNTIME_ENTRYPOINT
        
    return SourceRole.PRODUCTION_SOURCE
"""

files["entities.py"] = """\
from enum import Enum

class EntityType(str, Enum):
    INTERNAL_SYMBOL = "INTERNAL_SYMBOL"
    INTERNAL_MODULE = "INTERNAL_MODULE"
    STANDARD_LIBRARY = "STANDARD_LIBRARY"
    EXTERNAL_PACKAGE = "EXTERNAL_PACKAGE"
    EXTERNAL_FRAMEWORK = "EXTERNAL_FRAMEWORK"
    EXTERNAL_SERVICE = "EXTERNAL_SERVICE"
    DATABASE = "DATABASE"
    RUNTIME = "RUNTIME"
    BUILD_TOOL = "BUILD_TOOL"
    TESTING_FRAMEWORK = "TESTING_FRAMEWORK"
    LANGUAGE = "LANGUAGE"
    REPOSITORY_FRAMEWORK = "REPOSITORY_FRAMEWORK"
    UNKNOWN = "UNKNOWN"

class Entity:
    def __init__(self, name: str, type: EntityType, language: str = None):
        self.name = name
        self.type = type
        self.language = language
"""

files["evidence.py"] = """\
from dataclasses import dataclass, field
from typing import Optional, List
from enum import Enum
from .source_roles import SourceRole
from .entities import EntityType

class EvidenceKind(str, Enum):
    FRAMEWORK_IMPLEMENTATION = "FRAMEWORK_IMPLEMENTATION"
    DIRECT_IMPORT = "DIRECT_IMPORT"
    ACTUAL_USAGE = "ACTUAL_USAGE"
    RUNTIME_DEPENDENCY = "RUNTIME_DEPENDENCY"
    OPTIONAL_DEPENDENCY = "OPTIONAL_DEPENDENCY"
    DEV_DEPENDENCY = "DEV_DEPENDENCY"
    TEST_DEPENDENCY = "TEST_DEPENDENCY"
    CONFIGURATION = "CONFIGURATION"
    ADAPTER = "ADAPTER"
    RUNTIME_ENTRYPOINT = "RUNTIME_ENTRYPOINT"
    BUILD_CONFIGURATION = "BUILD_CONFIGURATION"
    DOCUMENTATION_REFERENCE = "DOCUMENTATION_REFERENCE"
    TEST_USAGE = "TEST_USAGE"
    EXAMPLE_USAGE = "EXAMPLE_USAGE"
    TRANSITIVE_DEPENDENCY = "TRANSITIVE_DEPENDENCY"
    INTERNAL_SYMBOL = "INTERNAL_SYMBOL"
    STANDARD_LIBRARY_USAGE = "STANDARD_LIBRARY_USAGE"

class Confidence(str, Enum):
    VERIFIED = "VERIFIED"
    INFERRED = "INFERRED"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"

@dataclass
class Evidence:
    repository_id: str
    file_path: Optional[str]
    line_start: Optional[int]
    line_end: Optional[int]
    source_role: SourceRole
    language: Optional[str]
    entity_name: str
    entity_type: EntityType
    evidence_kind: EvidenceKind
    production_relevance: bool
    confidence: Confidence
    explanation: str

@dataclass
class ClassificationResult:
    repo_category: str
    repo_structure: str
    primary_purpose: str
    primary_framework: Optional[str]
    testing_frameworks: List[str]
    languages: List[str]
    integrations: List[dict]
    architecture: str
    evidence: List[Evidence] = field(default_factory=list)
    confidence: Confidence = Confidence.UNKNOWN
    warnings: List[str] = field(default_factory=list)
"""

files["purpose.py"] = """\
from enum import Enum
from typing import List
from .evidence import Evidence, EvidenceKind, Confidence
from .source_roles import SourceRole

class RepoCategory(str, Enum):
    APPLICATION = "APPLICATION"
    FRAMEWORK = "FRAMEWORK"
    LIBRARY = "LIBRARY"
    SDK = "SDK"
    CLI = "CLI"
    TOOL = "TOOL"
    SERVER = "SERVER"
    LANGUAGE_RUNTIME = "LANGUAGE_RUNTIME"
    PLUGIN = "PLUGIN"
    SERVICE = "SERVICE"
    UNKNOWN = "UNKNOWN"

def determine_purpose(evidences: List[Evidence], metadata: dict) -> RepoCategory:
    # Uses strong evidence to determine purpose
    has_framework_impl = any(e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION for e in evidences)
    has_cli = any(e.entity_name in {"click", "typer", "commander", "cobra", "clap"} and e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY for e in evidences)
    has_server = metadata.get("is_server_runtime", False)
    
    if has_framework_impl:
        return RepoCategory.FRAMEWORK
    if has_cli:
        return RepoCategory.CLI
    if has_server:
        return RepoCategory.SERVER
        
    has_entrypoints = any(e.source_role == SourceRole.RUNTIME_ENTRYPOINT for e in evidences)
    if has_entrypoints:
        # Check if we have library indicators
        has_lib_exports = metadata.get("has_lib_exports", False)
        if has_lib_exports:
            return RepoCategory.LIBRARY
        return RepoCategory.APPLICATION
        
    has_build_config = any(e.evidence_kind == EvidenceKind.BUILD_CONFIGURATION for e in evidences)
    if has_build_config:
        return RepoCategory.LIBRARY
        
    return RepoCategory.UNKNOWN
"""

for path, content in files.items():
    with open(os.path.join(BASE_DIR, path), "w") as f:
        f.write(content)
print("Generated base models")
