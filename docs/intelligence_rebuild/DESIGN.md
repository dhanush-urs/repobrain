# Repository Intelligence Rebuild Design

## Core Principle

The new system must follow:
**SOURCE → EVIDENCE → ENTITY → ROLE → CLASSIFICATION → CONFIDENCE**

Not:
KEYWORD → TECHNOLOGY → GUESS

Every meaningful intelligence claim must have traceable evidence.

## New Module Structure

A new implementation boundary will be created at `apps/api/app/repo_intelligence/`.

```
apps/api/app/repo_intelligence/
    __init__.py
    evidence.py         # The canonical evidence schema and contracts
    source_roles.py     # Source role classification logic
    entities.py         # Entity type definitions and extraction
    purpose.py          # Repository purpose classifier
    frameworks.py       # Framework detection (provider vs consumer)
    integrations.py     # Integration detection (requires meaningful evidence)
    structure.py        # Repository structure detection (independent of purpose)
    architecture.py     # Architecture classification (evidence-backed only)
    confidence.py       # Confidence calculation logic
    classifier.py       # Main entry point unifying the pipeline
    validators.py       # Validation layer to reject claims before API/UI
```

## 1. Source Roles
Every file must first receive a source role based on path, filename, package structure, etc.
- `PRODUCTION_SOURCE`, `TEST`, `EXAMPLE`, `FIXTURE`, `DOCUMENTATION`, `CONFIGURATION`, `BUILD`, `CI`, `RUNTIME_ENTRYPOINT`, `GENERATED`, `VENDOR`, `UNKNOWN`
- Production evidence has higher authority than tests/examples/docs.

## 2. Entity Types & Language Boundaries
- Every detected entity must have an explicit type (e.g., `INTERNAL_SYMBOL`, `INTERNAL_MODULE`, `STANDARD_LIBRARY`, `EXTERNAL_PACKAGE`, `EXTERNAL_FRAMEWORK`, `EXTERNAL_SERVICE`).
- Cross-language detection requires actual evidence (don't claim Go frameworks in Python apps unless there's real cross-language evidence).

## 3. Evidence Contract
The single canonical schema for evidence (`repo_intelligence/evidence.py`):
- `repository_id`
- `file_path`, `line_start`, `line_end`
- `source_role`
- `language`
- `entity`, `entity_type`
- `evidence_kind` (e.g., `FRAMEWORK_IMPLEMENTATION`, `DIRECT_IMPORT`, `ACTUAL_USAGE`, `RUNTIME_DEPENDENCY`)
- `production_relevance`
- `confidence`
- `explanation`

## 4. Repository Purpose
Determines what the repository primarily provides, independent of the technologies it mentions:
- `APPLICATION`, `FRAMEWORK`, `LIBRARY`, `SDK`, `CLI`, `TOOL`, `SERVER`, `LANGUAGE_RUNTIME`, `PLUGIN`, `SERVICE`, `UNKNOWN`

## 5. Provider vs Consumer
- **Provider**: Repository implements/provides the framework.
- **Consumer**: Repository uses the framework.
Regex checks like `"class FastAPI"` alone will not be used; instead, we combine source role + package ownership + imports + implementation structure.

## 6. Internal & Standard Library Protection
- `fastapi.routing` in the FastAPI repo is an `INTERNAL_MODULE`, not an external framework.
- `os`, `sys`, `json` are `STANDARD_LIBRARY`, not external integrations.

## 7. Architecture & Confidence
- Architecture must be evidence-backed (e.g., deployable units, docker/k8s files, actual process boundaries).
- Confidence must represent evidence quality. Ten weak signals (README mentions) do not equate to a `VERIFIED` status.
- Negative evidence must be considered (e.g., if a candidate exists only in tests, it's not a production integration).

## 8. Single Source of Truth
The output will be a `RepositoryIntelligence` struct containing:
`repo_category`, `repo_structure`, `primary_purpose`, `primary_framework`, `testing_frameworks`, `languages`, `integrations`, `architecture`, `evidence`, `confidence`, `warnings`.
This will replace ad-hoc heuristics in the API consumers.
