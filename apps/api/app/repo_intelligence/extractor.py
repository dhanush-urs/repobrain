import re
from typing import List, Dict, Set
from .evidence import Evidence, EvidenceKind, Confidence
from .entities import EntityType
from .source_roles import determine_source_role, SourceRole

def extract_evidence(files: List[tuple], manifest_packages: Set[str]) -> List[Evidence]:
    """
    files: list of tuples (path, language, file_kind, content, line_count, is_generated, is_vendor, imports_list)
    """
    evidences = []
    
    # Very basic static analysis extraction, simulating what a real parser would do.
    # In production, this would use AST and actual symbol graphs.
    
    for path, lang, file_kind, content, _, is_gen, is_vendor, imports_list in files:
        if is_gen or is_vendor or not content:
            continue
            
        role = determine_source_role(path, is_gen, is_vendor)
        content_lower = content.lower()
        
        # Determine internal symbols/modules by looking at path
        # If path is 'fastapi/routing.py', then 'fastapi.routing' is internal
        
        # Simplified: Check testing frameworks
        testing_fws = {"pytest", "jest", "unittest", "mocha", "junit", "testify"}
        for fw in testing_fws:
            if fw in content_lower:
                kind = EvidenceKind.ACTUAL_USAGE if role in (SourceRole.TEST, SourceRole.FIXTURE) else EvidenceKind.TEST_USAGE
                evidences.append(Evidence(
                    repository_id="test",
                    file_path=path,
                    line_start=1,
                    line_end=1,
                    source_role=role,
                    language=lang,
                    entity_name=fw,
                    entity_type=EntityType.TESTING_FRAMEWORK,
                    evidence_kind=kind,
                    production_relevance=False,
                    confidence=Confidence.VERIFIED if role == SourceRole.TEST else Confidence.WEAK,
                    explanation=f"{fw} used in tests"
                ))

        # We will parse manifest packages
        for pkg in manifest_packages:
            # We don't know the exact type, assume EXTERNAL_PACKAGE unless known
            entity_type = EntityType.EXTERNAL_PACKAGE
            if pkg in {"fastapi", "flask", "django", "express", "react", "vue"}:
                entity_type = EntityType.EXTERNAL_FRAMEWORK
                
            evidences.append(Evidence(
                repository_id="test",
                file_path="manifest",
                line_start=1,
                line_end=1,
                source_role=SourceRole.CONFIGURATION,
                language=lang,
                entity_name=pkg,
                entity_type=entity_type,
                evidence_kind=EvidenceKind.RUNTIME_DEPENDENCY, # Assume runtime for now
                production_relevance=True,
                confidence=Confidence.INFERRED,
                explanation=f"{pkg} declared in manifest"
            ))
            
    return evidences
