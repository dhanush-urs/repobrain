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
    has_framework_impl = any(e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION for e in evidences)
    impl_fw = next((e.entity_name for e in evidences if e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION), None)
    
    has_cli = any(e.entity_name in {"click", "typer", "commander", "cobra", "clap"} and e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY for e in evidences)
    has_server = metadata.get("is_server_runtime", False)
    is_lang = metadata.get("is_language_runtime", False)
    is_tool = metadata.get("is_tool", False)
    is_cli = metadata.get("is_cli", False)
    has_lib = metadata.get("has_lib_exports", False)
    
    if is_lang:
        return RepoCategory.LANGUAGE_RUNTIME
    if has_server:
        return RepoCategory.SERVER
    if is_tool:
        return RepoCategory.TOOL
        
    if has_framework_impl:
        if impl_fw in ("click", "typer", "commander", "cobra", "clap"):
            return RepoCategory.CLI
        return RepoCategory.FRAMEWORK
        
    if has_cli and not has_lib:
        return RepoCategory.CLI
        
    if has_lib:
        return RepoCategory.LIBRARY
        
    if is_cli:
        return RepoCategory.CLI
        
    has_entrypoints = any(
        e.source_role == SourceRole.RUNTIME_ENTRYPOINT or e.evidence_kind == EvidenceKind.RUNTIME_ENTRYPOINT
        for e in evidences
    ) or metadata.get("monolith_entrypoint", False)
    if has_entrypoints:
        return RepoCategory.APPLICATION
        
    return RepoCategory.UNKNOWN
