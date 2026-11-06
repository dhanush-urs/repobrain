import re

with open('apps/api/app/repo_intelligence/purpose.py', 'r') as f:
    content = f.read()

replacement = """        
    has_build_config = any(e.evidence_kind == EvidenceKind.BUILD_CONFIGURATION for e in evidences)
    if has_build_config:
        return RepoCategory.LIBRARY
        
    if metadata.get("has_lib_exports", False):
        return RepoCategory.LIBRARY
        
    return RepoCategory.UNKNOWN"""

content = re.sub(r'    has_build_config = any.*?return RepoCategory\.UNKNOWN', replacement, content, flags=re.DOTALL)

with open('apps/api/app/repo_intelligence/purpose.py', 'w') as f:
    f.write(content)
