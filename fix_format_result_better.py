import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

replacement = """    def _format_result(self, res: ClassificationResult) -> dict:
        stack = {}
        
        # Build categories from evidence explicitly
        for e in res.evidence:
            cat = None
            if e.entity_type == EntityType.TESTING_FRAMEWORK:
                cat = "Testing Framework"
            elif e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION:
                cat = "Framework Implementation"
            elif e.evidence_kind == EvidenceKind.ACTUAL_USAGE and e.entity_type == EntityType.EXTERNAL_FRAMEWORK:
                # If it's the primary framework, don't list it as an integration/support
                if res.primary_framework and e.entity_name.lower() == res.primary_framework.lower():
                    continue
                cat = "Framework Support"
            elif e.evidence_kind == EvidenceKind.ACTUAL_USAGE:
                cat = "Direct Integrations"
            elif e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY:
                cat = "Dependencies"
                
            if cat:
                if cat not in stack:
                    stack[cat] = []
                # Avoid duplicates
                if not any(i["name"] == e.entity_name for i in stack[cat]):
                    stack[cat].append({
                        "name": e.entity_name,
                        "status": "VERIFIED" if e.confidence == Confidence.VERIFIED else "INFERRED",
                        "confidence": 1.0 if e.confidence == Confidence.VERIFIED else 0.5,
                        "evidence": [e.explanation]
                    })
                    
        return {
            "repo_type": res.repo_category,
            "repo_category": res.repo_category,
            "architecture_pattern": res.architecture,
            "architecture_pattern_confidence": 95 if res.confidence == Confidence.VERIFIED else 50,
            "architecture_evidence": [],
            "primary_framework": res.primary_framework,
            "stack": stack,
            "testing_frameworks": res.testing_frameworks,
            "repo_type_confidence": 95
        }"""

content = re.sub(r'    def _format_result.*?repo_type_confidence": 95\n        \}', replacement, content, flags=re.DOTALL)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
