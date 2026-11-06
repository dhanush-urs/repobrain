import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

replacement = """    def _format_result(self, res: ClassificationResult) -> dict:
        stack = {
            "Testing Framework": [{"name": fw, "status": "VERIFIED", "confidence": 1.0, "evidence": ["Detected in test suite"]} for fw in res.testing_frameworks],
            "Direct Integrations": [{"name": i["name"], "status": i["status"], "confidence": 1.0, "evidence": [e.explanation for e in i.get("evidence", [])]} for i in res.integrations]
        }
        
        # Filter out empty categories
        stack = {k: v for k, v in stack.items() if v}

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
