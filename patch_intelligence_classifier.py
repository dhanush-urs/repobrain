import re

with open('apps/api/app/repo_intelligence/classifier.py', 'r') as f:
    content = f.read()

helper_method = """
    def _determine_primary_framework(self, evidences: List[Evidence]) -> str:
        scores = {}
        for e in evidences:
            if e.entity_type not in (EntityType.EXTERNAL_FRAMEWORK, EntityType.REPOSITORY_FRAMEWORK):
                continue
                
            fw = e.entity_name
            if fw not in scores:
                scores[fw] = 0
                
            score = 0
            if e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION:
                score += 100
            elif e.evidence_kind == EvidenceKind.RUNTIME_ENTRYPOINT:
                score += 50
            elif e.evidence_kind == EvidenceKind.ACTUAL_USAGE:
                score += 20
            elif e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY:
                score += 5
                
            # Role multipliers
            from .evidence import SourceRole
            if e.source_role == SourceRole.PRODUCTION_SOURCE:
                score *= 1.0
            elif e.source_role in (SourceRole.TEST, SourceRole.FIXTURE):
                score *= 0.1
            elif e.source_role in (SourceRole.EXAMPLE, SourceRole.DOCUMENTATION):
                score *= 0.2
            elif e.source_role == SourceRole.CONFIGURATION:
                score *= 0.5
                
            scores[fw] += score
            
        if not scores:
            return None
            
        # Find the highest scoring framework
        best_fw, best_score = max(scores.items(), key=lambda x: x[1])
        if best_score >= 10:
            return best_fw
        return None

    def classify(self) -> ClassificationResult:
"""

content = content.replace("    def classify(self) -> ClassificationResult:", helper_method)

classify_replacement = """        # 5. Extract Frameworks and Testing Frameworks
        primary_framework = self._determine_primary_framework(valid_evidences)
        testing_frameworks = []
        languages = self.metadata.get("languages", [])
        
        for e in valid_evidences:
            if e.entity_type == EntityType.TESTING_FRAMEWORK and e.entity_name not in testing_frameworks:
                testing_frameworks.append(e.entity_name)"""

# replace the block in classify
content = re.sub(r'        # 5\. Extract Frameworks and Testing Frameworks.*?(?=        # 6\. Detect Integrations)', classify_replacement + '\n        \n', content, flags=re.DOTALL)

with open('apps/api/app/repo_intelligence/classifier.py', 'w') as f:
    f.write(content)

