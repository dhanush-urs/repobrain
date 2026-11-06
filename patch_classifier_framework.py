import re

# 1. Update repo_classifier_v2.py to add ACTUAL_USAGE for frameworks
with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

usage_code = """
            if imports:
                for imp in imports.split(','):
                    imp = imp.strip().lower()
                    if imp in STD_LIB_PYTHON:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1, line_end=1,
                            source_role=role, language=lang,
                            entity_name=imp,
                            entity_type=EntityType.STANDARD_LIBRARY,
                            evidence_kind=EvidenceKind.STANDARD_LIBRARY_USAGE,
                            production_relevance=(role == SourceRole.PRODUCTION_SOURCE),
                            confidence=Confidence.VERIFIED,
                            explanation="Standard library"
                        ))
                    elif imp in FRAMEWORKS:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1, line_end=1,
                            source_role=role, language=lang,
                            entity_name=imp,
                            entity_type=EntityType.EXTERNAL_FRAMEWORK,
                            evidence_kind=EvidenceKind.ACTUAL_USAGE,
                            production_relevance=(role == SourceRole.PRODUCTION_SOURCE),
                            confidence=Confidence.VERIFIED,
                            explanation="Imported in source"
                        ))
"""
content = re.sub(r'            if imports:.*?(?=\n            # Testing frameworks)', usage_code, content, flags=re.DOTALL)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)

