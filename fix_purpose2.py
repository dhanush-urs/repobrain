import re

with open('apps/api/app/repo_intelligence/purpose.py', 'r') as f:
    content = f.read()

replacement = """def determine_purpose(evidences: List[Evidence], metadata: dict) -> RepoCategory:
    # Uses strong evidence to determine purpose
    has_framework_impl = any(e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION for e in evidences)
    has_cli = any(e.entity_name in {"click", "typer", "commander", "cobra", "clap"} and e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY for e in evidences)
    has_server = metadata.get("is_server_runtime", False)
    is_lang = metadata.get("is_language_runtime", False)
    is_tool = metadata.get("is_tool", False)
    is_cli = metadata.get("is_cli", False)
    
    if is_lang:
        return RepoCategory.LANGUAGE_RUNTIME
    if is_tool:
        return RepoCategory.TOOL
    if has_framework_impl:
        return RepoCategory.FRAMEWORK
    if has_cli or is_cli:
        return RepoCategory.CLI
    if has_server:
        return RepoCategory.SERVER"""

content = re.sub(r'def determine_purpose.*?if has_server:\n        return RepoCategory\.SERVER', replacement, content, flags=re.DOTALL)

with open('apps/api/app/repo_intelligence/purpose.py', 'w') as f:
    f.write(content)
