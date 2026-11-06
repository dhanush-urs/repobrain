from typing import List, Dict, Any
from .evidence import Evidence, ClassificationResult, Confidence, EvidenceKind
from .purpose import determine_purpose
from .structure import detect_structure
from .architecture import detect_architecture
from .integrations import detect_integrations
from .confidence import calculate_overall_confidence
from .validators import validate_evidences
from .entities import EntityType

class IntelligenceClassifier:
    def __init__(self):
        self.evidences = []
        self.metadata = {}
        
    def add_evidence(self, evidence: Evidence):
        self.evidences.append(evidence)
        
    def set_metadata(self, key: str, value: Any):
        self.metadata[key] = value
        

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
            
        # Meta-frameworks (e.g. Next.js, Nuxt) wrap UI libraries (React, Vue)
        META_FRAMEWORKS = {"next", "next.js", "nuxt", "remix", "astro", "sveltekit"}
        for mf in META_FRAMEWORKS:
            if mf in scores and scores[mf] >= 10:
                scores[mf] *= 2.0

        # Find the highest scoring framework
        best_fw, best_score = max(scores.items(), key=lambda x: x[1])
        if best_score >= 10:
            return best_fw
        return None

    def classify(self) -> ClassificationResult:

        # 1. Validate evidences (drop bad claims)
        valid_evidences = validate_evidences(self.evidences)
        
        # 2. Determine Repository Purpose
        purpose = determine_purpose(valid_evidences, self.metadata)
        
        # 3. Determine Repository Structure
        structure = detect_structure(self.metadata)
        
        # 4. Determine Architecture
        architecture = detect_architecture(valid_evidences, self.metadata)
        
        # 5. Extract Frameworks and Testing Frameworks
        primary_framework = self._determine_primary_framework(valid_evidences)
        testing_frameworks = []
        languages = self.metadata.get("languages", [])
        
        for e in valid_evidences:
            if e.entity_type == EntityType.TESTING_FRAMEWORK and e.entity_name not in testing_frameworks:
                testing_frameworks.append(e.entity_name)
        
        # 6. Detect Integrations
        integrations = detect_integrations(valid_evidences)
        
        # 7. Calculate Confidence
        confidence = calculate_overall_confidence(valid_evidences)
        
        return ClassificationResult(
            repo_category=purpose.value,
            repo_structure=structure.value,
            primary_purpose=purpose.value,
            primary_framework=primary_framework,
            testing_frameworks=testing_frameworks,
            languages=languages,
            integrations=integrations,
            architecture=architecture.value,
            evidence=valid_evidences,
            confidence=confidence,
            warnings=[]
        )
