# Repository Intelligence Architecture Audit

## 1. Current Intelligence Pipeline

The existing intelligence pipeline flows through multiple loosely-coupled systems that process raw indexing data into high-level insights. Currently, there is a mix of determinism and overlapping responsibilities. The flow is generally:

1. **Repository Indexing**: Clones the repo, parses files, and builds basic tables (`File`, `Symbol`, `DependencyEdge`).
2. **File Classification**: `File.file_kind`, `File.language`, `File.is_test`, etc., are annotated.
3. **AST/Symbol Extraction**: Extracts classes, functions, and imports.
4. **Technology & Framework Detection**: `RepoClassifier` uses regex on imports and file contents (in tiers) to detect frameworks.
5. **Repository Classification**: `RepoClassifier` scores repo types (Monorepo, Library, Application, SDK) using heuristics based on file counts and directory patterns.
6. **Architecture Detection**: `RepoClassifier` scores architectural patterns (Microservices, Event-Driven, Clean) via folder name checking.
7. **Overview Insights Service**: `OverviewInsightsService` aggregates counts, determines primary framework, and merges classification data into a single UI-friendly structure.
8. **Repository Brain & Blueprint API**: Higher-level agents/endpoints consume `OverviewInsightsService` or `RepoIntelligence` summaries and serve them to the UI.

## 2. Existing Modules

- `app.services.repo_classifier.RepoClassifier`: Main deterministic logic for framework, architecture, and repo-type classification. Currently uses regexes and tier-based scoring.
- `app.services.overview_insights_service.OverviewInsightsService`: Aggregates DB signals and calls `RepoClassifier` to create the final `RepositoryMetadata` struct for the frontend Overview page.
- `app.intelligence.repository_intelligence_orchestrator.RepositoryIntelligenceOrchestrator`: Orchestrates the graph build, workflow extraction, and brain generation (often used for queries/RAG).
- `app.brain.repository_brain.*`: Various classes that maintain the LLM "brain" artifacts.
- `app.api.v1.intelligence`: Predictive / decision-intelligent endpoints (Simulate, Action Priority, Risk Forecast).

## 3. Existing Schemas

- `RepositoryIntelligence`: (DB Model) The persistent artifact of repo memory. Holds arrays for `frameworks`, `build_tools`, `test_frameworks`, and texts for domain summaries.
- `FrameworkDetectionResult`: Internal class in `RepoClassifier` that holds `name`, `category`, `evidence_kind`, `status`, `evidence`, `confidence`.
- `RepositoryMetadata`: Built dynamically by `OverviewInsightsService`, returned to clients.
- `EvidenceRef`: Used by `RepoClassifier` to return basic evidence points.

## 4. Existing Persistence

- `repo_intelligence` table: Stores repo-wide summaries (language, frameworks, top level dirs, etc.).
- `Repository.summary`: The JSON output of `RepoClassifier` is sometimes cached here (`_classification_version` = 3).
- `Repository.detected_frameworks`: Used as a fallback/cache for primary framework.
- `agent_result` table: Stores results of intelligence and flow agents.

## 5. Existing APIs

- `GET /repos/{id}/overview-insights`: Calls `OverviewInsightsService` (via its router, not shown directly in `intelligence.py`).
- `POST /repos/{id}/simulate`: What-if simulation for fixing repository indexing metrics.
- `GET /repos/{id}/action-priority`: Returns top actions for improving indexing health.
- `POST /repos/{id}/risk-forecast`: Risk impact forecasting.
- `GET /repos/{id}/confidence-stability`: Variance of intelligence results.

## 6. Existing Consumers

- **Frontend Overview Page**: Consumes `OverviewInsightsService` output.
- **Repository Brain / RAG**: Uses the classifications to ground LLM contexts.
- **Blueprint API**: Consumes the architecture and framework classifications.

## 7. Existing Tests

- Expectation: Existing test suites include `pytest` regression tests for intelligence APIs, RepoBrain, and Blueprint endpoints.
- Expectation: Ground truth tests must not be broken during the rebuild. Playwright UI tests will also validate the Overview frontend.

## 8. What Will Be Preserved

- Raw repository cloning, file discovery, and AST parsing.
- Indexing pipelines that generate `File`, `Symbol`, and `DependencyEdge`.
- Semantic enrichment, symbol graphs, dependency graphs.
- Workflow extraction and embeddings.
- Playwright infrastructure and the `Ask Repo` capabilities.
- The UI frontend (it will consume the exact same payload shape, or cleanly adapted shapes).

## 9. What Will Be Replaced

- The internal `RepoClassifier` will be entirely rebuilt to follow the strict `SOURCE → EVIDENCE → ENTITY → ROLE → CLASSIFICATION → CONFIDENCE` principle.
- The `OverviewInsightsService` will be updated to consume the new canonical intelligence result without independent re-classification.
- `repo_intelligence` schemas may be updated to support the new standardized evidence schema instead of ad-hoc JSON arrays.
- Elimination of regex-based keyword guessing without verifiable code usage.
- Elimination of directory-name-based architecture guessing.

## 10. Migration Risks

- **UI Breakage**: If the unified `RepositoryIntelligence` result schema changes drastically, the Overview React components may fail to render (`object-as-child` errors).
- **LLM Context Degradation**: The Ask Repo / Brain systems depend on the existing summaries. A change in the classification format must still yield rich string summaries.
- **Lost Classifications**: The new strict evidence model will likely drop many previously "detected" technologies because they lack real evidence. Users might interpret this as a bug rather than an improvement unless communicated well.
- **Testing Cascades**: Ground-truth assertions might fail if the old classifier was hardcoded to expect certain test results.
