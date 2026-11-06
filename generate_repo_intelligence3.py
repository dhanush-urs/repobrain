import os

BASE_DIR = "apps/api/app/repo_intelligence"
files = {}

files["classifier.py"] = """\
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
        primary_framework = None
        testing_frameworks = []
        languages = self.metadata.get("languages", [])
        
        for e in valid_evidences:
            if e.entity_type == EntityType.TESTING_FRAMEWORK and e.entity_name not in testing_frameworks:
                testing_frameworks.append(e.entity_name)
            
            if e.entity_type == EntityType.EXTERNAL_FRAMEWORK or e.entity_type == EntityType.REPOSITORY_FRAMEWORK:
                # Basic heuristic for primary for now
                if e.evidence_kind in (EvidenceKind.FRAMEWORK_IMPLEMENTATION, EvidenceKind.RUNTIME_ENTRYPOINT, EvidenceKind.ACTUAL_USAGE):
                    if not primary_framework:
                        primary_framework = e.entity_name
        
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
"""

for path, content in files.items():
    with open(os.path.join(BASE_DIR, path), "w") as f:
        f.write(content)
print("Generated classifier")
