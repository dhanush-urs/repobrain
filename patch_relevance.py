import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

# Only add to stack if production_relevance is True, unless it's a testing framework
replacement = """    def _format_result(self, res: ClassificationResult) -> dict:
        stack = {}
        
        # Build categories from evidence explicitly
        for e in res.evidence:
            if not e.production_relevance and e.entity_type != EntityType.TESTING_FRAMEWORK:
                continue
                
            cat = None"""

content = re.sub(r'    def _format_result\(self, res: ClassificationResult\) -> dict:\n        stack = \{\}\n        \n        # Build categories from evidence explicitly\n        for e in res\.evidence:\n            cat = None', replacement, content)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
