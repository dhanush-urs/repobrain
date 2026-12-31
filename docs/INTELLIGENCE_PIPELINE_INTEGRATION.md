# RepoBrain Intelligence Pipeline Integration Guide

## Overview

The RepoBrain intelligence pipeline has been completely rewritten with evidence-based detection systems. This guide explains how to integrate the new detectors into the existing system.

## New Components

### 1. Technology Detector (`technology_detector.py`)
**Purpose**: Deterministic technology detection with priority order
**Priority**: go.mod → Cargo.toml → pom.xml → build.gradle → composer.json → package.json → pyproject.toml → requirements.txt → Dockerfiles → lockfiles
**Returns**: Primary language, technologies with confidence scores, evidence sources

**Usage**:
```python
from app.parsers.technology_detector import detect_technologies

result = detect_technologies(repo_root)
# Returns:
# {
#     "primary_language": "Go",
#     "technologies": [{"name": "Gin", "confidence": 0.95, "source": "go.mod"}],
#     "confidence": 0.95,
#     "evidence": ["Found go.mod"]
# }
```

### 2. API Detector (`api_detector.py`)
**Purpose**: Framework-specific API endpoint detection
**Supported Frameworks**: FastAPI, Express, Gin, Echo, Fiber, Chi, Go net/http, Django, Flask, Laravel, Spring, NestJS, Rails, ASP.NET
**Returns**: API endpoints with method, path, handler, file, line, confidence, framework

**Usage**:
```python
from app.parsers.api_detector import detect_apis

result = detect_apis(repo_root, detected_frameworks=["Gin"])
# Returns:
# {
#     "endpoints": [{"method": "GET", "path": "/api/users", ...}],
#     "frameworks_detected": ["Gin"],
#     "total_endpoints": 15,
#     "confidence": 0.92
# }
```

### 3. Domain Detector (`domain_detector.py`)
**Purpose**: Business domain detection using import graph and folder hierarchy
**Domains**: Authentication, Users, Repositories, Storage, Workflow, Database, Payments, Notifications, Projects, Files, Settings, Realtime, Analytics, AI, Deployment, Infrastructure
**Returns**: Domains with confidence scores and evidence

**Usage**:
```python
from app.parsers.domain_detector import detect_domains

result = detect_domains(repo_root)
# Returns:
# {
#     "domains": [{"name": "Authentication", "confidence": 0.85, "evidence": [...]}],
#     "primary_domain": "Authentication",
#     "confidence": 0.85
# }
```

### 4. System Type Detector (`system_type_detector.py`)
**Purpose**: System type detection from folder structure and file evidence
**Types**: Git Hosting Platform, Backend Framework, Developer Platform, BaaS, Workflow Automation, CMS, ERP, CRM, Database Platform, AI Platform, Developer Tool
**Returns**: System type with confidence and evidence

**Usage**:
```python
from app.parsers.system_type_detector import detect_system_type

result = detect_system_type(repo_root)
# Returns:
# {
#     "system_type": "Git Hosting Platform",
#     "confidence": 0.90,
#     "evidence": ["folder signals: 5"],
#     "alternative_types": [...]
# }
```

### 5. Architecture Detector (`architecture_detector.py`)
**Purpose**: Architecture pattern detection with confidence
**Patterns**: Layered, Hexagonal, Clean Architecture, DDD, Microservices, Modular Monolith, Event Driven, CQRS, Serverless, Hybrid
**Returns**: Architecture patterns with confidence scores

**Usage**:
```python
from app.parsers.architecture_detector import detect_architecture

result = detect_architecture(repo_root)
# Returns:
# {
#     "primary_architecture": "Layered",
#     "confidence": 0.88,
#     "evidence": ["folder signals: 3"],
#     "is_mixed": false,
#     "alternative_architectures": [...]
# }
```

### 6. Validation Layer (`validation_layer.py`)
**Purpose**: Validate detected intelligence against actual file evidence
**Validates**: APIs, environment variables, frameworks, languages, services, database tables
**Returns**: Validation results with confidence scores and error details

**Usage**:
```python
from app.parsers.validation_layer import validate_intelligence

result = validate_intelligence(repo_root, intelligence_data)
# Returns:
# {
#     "is_valid": true,
#     "overall_confidence": 0.92,
#     "validations": {...},
#     "errors": []
# }
```

### 7. Noise Filter (`noise_filter.py`)
**Purpose**: Centralized noise filtering for consistent exclusion
**Excludes**: tests/, docs/, examples/, scripts/, fixtures/, vendor/, node_modules/, dist/, coverage/, generated/, mock/, benchmark/, Makefiles, CI configs, Swagger generators
**Returns**: Filtered file/directory lists

**Usage**:
```python
from app.parsers.noise_filter import scan_repository, get_source_files

dirs, files = scan_repository(repo_root, max_depth=6)
source_files = get_source_files(repo_root)
```

### 8. Rebuild Prompt Generator (`rebuild_prompt_generator.py`)
**Purpose**: Evidence-based rebuild prompt generation with validation
**Returns**: Complete rebuild prompt with all detection results and validation status

**Usage**:
```python
from app.parsers.rebuild_prompt_generator import generate_rebuild_prompt_for_repo

result = generate_rebuild_prompt_for_repo(repo_root)
# Returns:
# {
#     "technologies": {...},
#     "architecture": {...},
#     "domains": {...},
#     "apis": {...},
#     "system_type": {...},
#     "validation": {...},
#     "rebuild_prompt": "..."
# }
```

## Integration Steps

### Step 1: Update RepoIntelligenceService

Modify `app/services/repo_intelligence_service.py` to use the new detectors:

```python
from app.parsers.technology_detector import detect_technologies
from app.parsers.api_detector import detect_apis
from app.parsers.domain_detector import detect_domains
from app.parsers.system_type_detector import detect_system_type
from app.parsers.architecture_detector import detect_architecture
from app.parsers.rebuild_prompt_generator import generate_rebuild_prompt_for_repo

class RepoIntelligenceService:
    def build_repo_intelligence(self, repository: Repository) -> RepoIntelligence:
        # Use new deterministic detection
        tech_data = detect_technologies(repository.local_path)
        api_data = detect_apis(repository.local_path, [t["name"] for t in tech_data["technologies"]])
        domain_data = detect_domains(repository.local_path)
        system_type_data = detect_system_type(repository.local_path)
        arch_data = detect_architecture(repository.local_path)
        
        # Generate rebuild prompt with validation
        rebuild_data = generate_rebuild_prompt_for_repo(repository.local_path)
        
        # Update RepoIntelligence record with new data
        # ...
```

### Step 2: Update Repository Model

Add new fields to `app/db/models/repo_intelligence.py`:

```python
class RepoIntelligence(Base):
    # Add these new fields
    detected_technologies = Column(JSON)  # New technology detector results
    detected_apis = Column(JSON)  # API detection results
    detected_domains = Column(JSON)  # Domain detection results
    detected_system_type = Column(JSON)  # System type detection results
    detected_architecture = Column(JSON)  # Architecture detection results
    validation_results = Column(JSON)  # Validation layer results
    rebuild_prompt = Column(Text)  # Generated rebuild prompt
    overall_confidence = Column(Float)  # Overall confidence score
```

### Step 3: Create Migration

Create a database migration for the new fields:

```bash
alembic revision --autogenerate -m "Add new intelligence fields"
alembic upgrade head
```

### Step 4: Update API Endpoints

Update `app/api/v1/intelligence.py` to return the new detection results:

```python
@router.get("/repositories/{repo_id}/intelligence")
async def get_repository_intelligence(repo_id: str):
    intelligence = repo_intelligence_service.get_repo_intelligence(repo_id)
    return {
        "technologies": intelligence.detected_technologies,
        "apis": intelligence.detected_apis,
        "domains": intelligence.detected_domains,
        "system_type": intelligence.detected_system_type,
        "architecture": intelligence.detected_architecture,
        "validation": intelligence.validation_results,
        "rebuild_prompt": intelligence.rebuild_prompt,
        "overall_confidence": intelligence.overall_confidence,
    }
```

## Testing

### Run the Test Script

```bash
python3 repobrain/scripts/test_intelligence_pipeline.py <repo_path> <repo_name>
```

### Test Against Known Repositories

```bash
# Test PocketBase
python3 repobrain/scripts/test_intelligence_pipeline.py /path/to/pocketbase pocketbase

# Test Appwrite
python3 repobrain/scripts/test_intelligence_pipeline.py /path/to/appwrite appwrite

# Test Gitea
python3 repobrain/scripts/test_intelligence_pipeline.py /path/to/gitea gitea
```

### Expected Results

- **Technology Detection**: >99% accuracy
- **API Detection**: >98% accuracy
- **Architecture Detection**: >95% accuracy
- **Business Domain Detection**: >95% accuracy
- **Rebuild Prompt**: >95% accuracy

## Key Improvements

1. **Deterministic Technology Detection**: No more random language inference. Uses priority-ordered manifest files.
2. **Framework-Specific API Detection**: Only detects APIs from supported frameworks, ignoring noise.
3. **Evidence-Based Domain Detection**: Uses import graph and folder hierarchy, not identifier names.
4. **System Type Detection**: Infers from actual evidence, never defaults to generic "Full Stack Application."
5. **Architecture Detection**: Returns confidence scores and supports mixed architectures.
6. **Validation Layer**: Rejects hallucinations by checking against actual file evidence.
7. **Centralized Noise Filtering**: Consistent exclusion of tests, docs, examples, etc.
8. **Confidence Thresholding**: Returns "UNKNOWN" instead of guessing when confidence <80%.

## Migration Notes

### Breaking Changes

- Old `framework_detector.py` and `language_detector.py` are replaced by `technology_detector.py`
- Old LLM-based intelligence generation is replaced by deterministic detection
- Confidence scores are now required for all detection results

### Backward Compatibility

To maintain backward compatibility, you can:

1. Keep old detectors as fallback
2. Map old field names to new field names in API responses
3. Gradually migrate consumers to use new fields

### Performance Considerations

The new detection system is:
- **Faster**: No LLM calls for basic detection
- **More Accurate**: Evidence-based instead of generative
- **More Reliable**: Deterministic results with confidence scores

## Troubleshooting

### Issue: Low Confidence Scores

**Cause**: Insufficient evidence in repository
**Solution**: 
- Check if manifest files exist
- Verify noise filtering isn't excluding important files
- Review confidence thresholds in detectors

### Issue: False Positives in Technology Detection

**Cause**: Generic package names matching technology patterns
**Solution**:
- Review technology mappings in `_TECHNOLOGIES` constants
- Add more specific patterns
- Increase confidence thresholds

### Issue: Missing APIs

**Cause**: Framework not supported or files excluded by noise filter
**Solution**:
- Add framework patterns to `_FRAMEWORK_PATTERNS`
- Review noise filter exclusions
- Check file extensions match framework expectations

## Future Enhancements

1. **Additional Framework Support**: Add more frameworks to API detector
2. **Database Detection**: Add database schema detection
3. **Environment Variable Detection**: Add .env file parsing
4. **Service Detection**: Add microservice boundary detection
5. **Performance Optimization**: Cache detection results
6. **Machine Learning**: Use ML to improve confidence scoring

## Support

For issues or questions:
1. Check the test script output for detailed diagnostics
2. Review validation errors for specific issues
3. Check logs for detector-specific warnings
4. Verify repository structure matches expectations
