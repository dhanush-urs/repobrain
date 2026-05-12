# Requirements Document

## Introduction

This feature redesigns the Repository Overview page (`/repos/[repoId]`) in RepoBrain to deliver an enterprise-grade, AI-native, visually premium experience. The redesign removes three existing sections (System Health card, Graph Coverage section, Knowledge Graph text section) and adds three new data-driven sections: a Total Files stat card, a Language Distribution bar chart, and a Smart Stack Detection section. All new data must be derived from actual indexed repository data — no mock values, no hardcoded stacks. A single aggregated endpoint (`GET /api/v1/repos/{repo_id}/overview-insights`) serves all three data payloads in one request, computing results via direct indexed aggregation queries against File_DB. Existing routing, APIs unrelated to the overview, graph engine, websocket logic, sidebar, navigation, and global styles must remain untouched.

## Glossary

- **Overview_Page**: The React Server Component at `apps/web/app/repos/[repoId]/page.tsx` that renders the repository overview.
- **RepoSummaryGrid**: The existing component at `apps/web/components/repo/RepoSummaryGrid.tsx` that renders the four stat cards (Branch, Language, Framework, Status).
- **SystemHealthPanel**: The existing collapsible component at `apps/web/components/repo/SystemHealthPanel.tsx` that renders the System Health section — to be removed from the Overview page.
- **SystemSignals**: The existing inline signal bar component rendered on the Overview page — to be preserved.
- **Total_Files_Card**: The new stat card component displaying the count of indexed, non-ignored files.
- **Language_Distribution_Chart**: The new vertical bar chart component displaying file counts per language, built using custom Tailwind/CSS styling and existing project UI primitives.
- **Smart_Stack_Detector**: The backend service that infers the repository tech stack deterministically from indexed file data and configuration files — no LLM inference.
- **Stack_Detection_Section**: The new frontend section component that renders the Smart Stack Detection UI.
- **Ignored_Paths**: Directories excluded from file counts and language distribution: `node_modules`, `.git`, `dist`, `build`, `coverage`, `cache`, and any path segment matching `generated` or `temp`.
- **File_DB**: The PostgreSQL `files` table, accessed via SQLAlchemy, containing `path`, `language`, `is_generated`, `is_vendor`, `is_test`, `framework_hints`, and `imports_list` columns.
- **API_Base**: The FastAPI backend at `apps/api/app`, served under `/api/v1`.
- **Overview_Insights_Endpoint**: The single aggregated endpoint `GET /api/v1/repos/{repo_id}/overview-insights` that returns `totalFiles`, `languages`, and `stack` in one response, computed via direct indexed SQLAlchemy aggregation queries against File_DB.
- **Card_Style**: The visual style defined by the existing `Card` component (`surface-flat p-4 rounded-[4px]`) and the stat card pattern in `RepoSummaryGrid`.
- **Stack_Categories**: The six classification buckets used by Smart_Stack_Detector: `Frontend`, `Backend`, `Infra`, `AI`, `Database`, `DevOps`.

## Requirements

---

### Requirement 1: Remove Deprecated Overview Sections

**User Story:** As a developer using RepoBrain, I want the Overview page to show only relevant, high-signal information, so that I can quickly understand a repository without noise from low-value sections.

#### Acceptance Criteria

1. THE Overview_Page SHALL NOT render the `SystemHealthPanel` component.
2. THE Overview_Page SHALL NOT render any "Graph Coverage" section, card, or text block.
3. THE Overview_Page SHALL NOT render any "Knowledge Graph" text section or descriptive block.
4. WHEN the deprecated sections are removed, THE Overview_Page SHALL NOT display any empty gaps, blank containers, or placeholder whitespace where those sections previously appeared.
5. THE Overview_Page SHALL preserve all other existing sections: the repository header, the `SystemSignals` inline bar (when analysis is ready), the `RepoRecoveryPanel` (when status is failed), the pending/unknown state notice, and the `RepoSummaryGrid`.

---

### Requirement 2: Total Files Stat Card

**User Story:** As a developer, I want to see the total number of indexed files in a repository at a glance, so that I can quickly gauge the repository's size without navigating to the Files page.

#### Acceptance Criteria

1. THE Overview_Page SHALL render a `Total_Files_Card` stat card within the `RepoSummaryGrid` grid alongside the existing Branch, Language, Framework, and Status cards.
2. WHEN the repository status is `ready`, THE Total_Files_Card SHALL display the file count returned by the Overview_Insights_Endpoint for that repository, where the count excludes files whose paths contain any segment from Ignored_Paths and excludes files where `is_generated` is true or `is_vendor` is true.
3. THE Total_Files_Card SHALL match the Card_Style exactly: same border radius, typography scale (`text-[10px] font-bold uppercase tracking-widest text-tertiary` label, `text-body font-bold` value), dark background, and hover behavior.
4. WHILE the file count is loading, THE Total_Files_Card SHALL display a skeleton placeholder of the same dimensions as the other stat cards, with no layout shift relative to the surrounding grid.
5. IF the Overview_Insights_Endpoint returns an error or the `totalFiles` field is absent, THEN THE Total_Files_Card SHALL display `"—"` as the value rather than `"0"` or an error message.
6. THE file count returned by the Overview_Insights_Endpoint SHALL be computed via a direct indexed aggregation query against File_DB — THE API_Base SHALL NOT perform a recursive filesystem scan on each request to the Overview_Insights_Endpoint.

---

### Requirement 3: Language Distribution Bar Chart

**User Story:** As a developer, I want to see a visual breakdown of programming languages used in a repository, so that I can immediately understand the technology composition without reading raw file lists.

#### Acceptance Criteria

1. THE Overview_Page SHALL render a `Language_Distribution_Chart` section below the `RepoSummaryGrid` when the repository status is `ready` and at least one language is detected.
2. THE Language_Distribution_Chart SHALL use a custom Tailwind/CSS vertical bar chart built using existing project UI primitives and styling utilities, with a fixed chart height to prevent layout shift during loading or hydration.
3. WHEN language data is available, THE Language_Distribution_Chart SHALL display one bar per language, where each bar's height represents the count of files in File_DB for that language, excluding files whose paths contain any segment from Ignored_Paths and excluding files where `is_generated` is true or `is_vendor` is true.
4. THE Language_Distribution_Chart SHALL display the language name below each bar and the file count above or inside each bar.
5. WHEN a user hovers over a bar, THE Language_Distribution_Chart SHALL display a tooltip showing the language name and exact file count.
6. THE Language_Distribution_Chart SHALL use a dark premium aesthetic with minimal clean bars, soft border radius on the container, and no bright or saturated colors — consistent with the existing dark UI palette.
7. THE Language_Distribution_Chart SHALL be responsive and adapt to the container width without horizontal overflow.
8. WHILE language data is loading, THE Language_Distribution_Chart SHALL display a loading skeleton of the same fixed height as the chart container, with no layout shift.
9. IF no language data is available or the repository is not ready, THEN THE Language_Distribution_Chart SHALL NOT render (no empty container, no placeholder text).
10. THE Smart_Stack_Detector SHALL determine each file's language using the parser/indexer-detected language stored in File_DB as the primary source, falling back to extension-based mapping only when no parser-detected language is recorded — THE language distribution SHALL NOT be derived solely from file extensions.
11. THE language detection SHALL correctly classify files with extensions including `.tsx`, `.jsx`, `.mjs`, `.cjs`, `.ipynb`, and framework-specific file types.
12. THE Language_Distribution_Chart SHALL render at most 12 language bars. IF the repository contains more than 12 detected languages, THE chart SHALL display the top 12 by file count and aggregate all remaining languages into a single "Other" bar showing the combined file count of all excluded languages.

---

### Requirement 4: Smart Stack Detection Section

**User Story:** As a developer onboarding to an unfamiliar repository, I want to see the detected technology stack organized by category, so that I can immediately understand what frameworks, tools, and infrastructure the project uses without reading configuration files manually.

#### Acceptance Criteria

1. THE Overview_Page SHALL render a `Stack_Detection_Section` near the bottom of the page when the repository status is `ready` and at least one stack technology is detected.
2. THE Stack_Detection_Section SHALL display detected technologies grouped into the Stack_Categories (`Frontend`, `Backend`, `Infra`, `AI`, `Database`, `DevOps`) — displaying only categories that contain at least one detected technology.
3. THE Smart_Stack_Detector SHALL infer technologies exclusively from deterministic signals in indexed repository data: `framework_hints` and `imports_list` columns in File_DB, and file paths matching known configuration file names including `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, `docker-compose.yml`, lockfiles (`package-lock.json`, `yarn.lock`, `poetry.lock`), framework config files (`next.config.js`, `vite.config.ts`, `tailwind.config.js`, etc.), environment configs, and build configs.
4. THE Smart_Stack_Detector SHALL NOT use LLM inference for stack detection; all detections SHALL be produced by a deterministic classification mapping applied to the signals described in criterion 3.
5. THE Smart_Stack_Detector SHALL NOT use hardcoded per-repository stacks; all detections SHALL be derived from the actual file data of the repository being analyzed.
6. WHEN a technology is detected, THE Smart_Stack_Detector SHALL assign it to exactly one of the Stack_Categories based on a deterministic classification mapping.
7. THE Smart_Stack_Detector SHALL produce internal confidence and source metadata for each detected technology in the form `{ "name": <string>, "confidence": <float 0–1>, "source": <string> }` — this metadata SHALL be used for backend ranking and deduplication only and SHALL NOT be exposed in the Overview_Insights_Endpoint response; the frontend SHALL receive only the normalized technology name strings.
8. THE Stack_Detection_Section SHALL render each category as a large rounded dark container with monospace-formatted technology names listed inside.
9. THE Stack_Detection_Section SHALL render a copy button in the top-right corner of each category container that, WHEN clicked, copies the formatted technology list for that category to the clipboard as plain text.
10. WHEN the copy button is clicked, THE Stack_Detection_Section SHALL provide visual feedback (e.g., icon change or brief label change to "Copied") for at least 1500ms before reverting.
11. THE Stack_Detection_Section SHALL use clean spacing, soft borders, and a minimal premium aesthetic consistent with the existing dark UI design language.
12. WHILE stack data is loading, THE Stack_Detection_Section SHALL display loading skeletons matching the expected layout of the category containers, with no layout shift.
13. IF no stack technologies are detected or the repository is not ready, THEN THE Stack_Detection_Section SHALL NOT render (no empty container, no placeholder text).
14. THE Smart_Stack_Detector SHALL normalize and deduplicate technology names across all detection signals before returning data to the frontend. Deduplication SHALL apply canonical name resolution, for example: "Next" and "Next.js" SHALL resolve to "Next.js"; "PostgreSQL" and "Postgres" SHALL resolve to "Postgres". The frontend SHALL never receive duplicate technology names within the same Stack_Category.
15. THE copy button in each Stack_Detection_Section category container SHALL be fully keyboard-navigable (reachable and activatable via Tab and Enter/Space), SHALL include an `aria-label` attribute describing its action (e.g., `aria-label="Copy Frontend stack"`), and SHALL display a visible focus ring consistent with the project's existing focus styles — no accessibility regression SHALL be introduced.

---

### Requirement 5: Aggregated Overview Insights Endpoint

**User Story:** As a frontend developer, I want a single API endpoint that returns all overview data in one request, so that the Overview page requires fewer network round-trips and frontend state management is simpler.

#### Acceptance Criteria

1. THE API_Base SHALL expose a `GET /api/v1/repos/{repo_id}/overview-insights` endpoint (the Overview_Insights_Endpoint) that returns a single JSON response containing `totalFiles`, `languages`, and `stack` fields.
2. THE Overview_Insights_Endpoint response SHALL conform to the following shape:
   ```json
   {
     "totalFiles": <integer>,
     "languages": [
       { "name": <string>, "count": <integer> }
     ],
     "stack": {
       "Frontend": [<string>],
       "Backend": [<string>],
       "Infra": [<string>],
       "AI": [<string>],
       "Database": [<string>],
       "DevOps": [<string>]
     }
   }
   ```
   where `languages` is sorted by count descending, empty Stack_Categories arrays are omitted from the `stack` object, and `totalFiles` is an integer ≥ 0.
3. THE Overview_Insights_Endpoint SHALL compute all data via direct indexed SQLAlchemy aggregation queries against File_DB — it SHALL NOT trigger a live filesystem scan, and there is no separate cache layer, no ingestion-time cache write, and no cache invalidation logic.
4. THE Overview_Insights_Endpoint SHALL respond within 500ms for repositories with up to 10,000 indexed files, given that all queries are scoped by the indexed `repository_id` column.
5. WHEN a repository is re-indexed, the next request to the Overview_Insights_Endpoint SHALL automatically reflect the updated repository state, because the endpoint reads directly from File_DB and the existing ingestion pipeline atomically replaces all File rows for the repository.
6. IF the Overview_Insights_Endpoint is called for a repository that has not yet been indexed or that contains no files, THEN THE Overview_Insights_Endpoint SHALL return a valid response with `totalFiles: 0`, `languages: []`, and `stack: {}` rather than a 4xx or 5xx error.
7. THE Overview_Insights_Endpoint SHALL always return a fully consistent snapshot of the current File_DB state for the repository — partial or mixed results are not possible because all three aggregations query the same File_DB rows within a single request.
8. THE `languages` array in the Overview_Insights_Endpoint response SHALL be sorted descending by `count`; for languages with equal counts, the sort SHALL be secondarily alphabetical by `name` — this ensures a stable, deterministic order for UI rendering and snapshot tests.
9. THE technology name arrays within each Stack_Category in the `stack` object SHALL be sorted alphabetically — this ensures a stable, deterministic order for UI rendering and snapshot tests.
10. THE Overview_Insights_Endpoint response SHALL NOT include confidence scores, source paths, raw import lists, or any parser metadata in its payload. The `stack` object SHALL contain only normalized technology name strings. All confidence and source metadata SHALL remain internal to the Smart_Stack_Detector backend service.

---

### Requirement 6: Loading and Failure States

**User Story:** As a developer, I want the Overview page to handle loading and error conditions gracefully, so that partial failures do not crash the page or produce a blank screen.

#### Acceptance Criteria

1. WHILE the Overview_Insights_Endpoint response is pending, THE Overview_Page SHALL display skeleton loaders for the Total_Files_Card, Language_Distribution_Chart, and Stack_Detection_Section at their expected positions and dimensions.
2. THE skeleton loaders SHALL have the same dimensions as their loaded counterparts so that no layout shift occurs when data arrives or when the page hydrates.
3. IF the Overview_Insights_Endpoint returns a non-2xx response or a network error, THEN THE Overview_Page SHALL continue to render all other existing page sections without throwing an unhandled exception or displaying a blank page.
4. IF the Overview_Insights_Endpoint fails, THEN THE Total_Files_Card SHALL display `"—"` as its value.
5. IF the Overview_Insights_Endpoint fails, THEN THE Language_Distribution_Chart SHALL NOT render.
6. IF the Overview_Insights_Endpoint fails, THEN THE Stack_Detection_Section SHALL NOT render.
7. THE Overview_Page SHALL NOT crash or display an error boundary for the entire page when only the overview-insights data is unavailable.
8. IF a repository contains zero indexed files (i.e., `totalFiles` is 0 in the Overview_Insights_Endpoint response), THEN THE Total_Files_Card SHALL display `"0"` as its value (not `"—"`, which is reserved for error/unavailable states).
9. IF a repository contains zero indexed files, THEN THE Language_Distribution_Chart SHALL NOT render.
10. IF a repository contains zero indexed files, THEN THE Stack_Detection_Section SHALL NOT render.

---

### Requirement 7: Design Language Consistency

**User Story:** As a developer, I want the redesigned Overview page to feel visually cohesive with the rest of RepoBrain, so that the new sections do not look out of place or break the premium engineering-tool aesthetic.

#### Acceptance Criteria

1. THE Overview_Page SHALL apply the same spacing system (`space-y-6` between sections) used by the existing page layout for all new sections.
2. THE Total_Files_Card, Language_Distribution_Chart, and Stack_Detection_Section SHALL use only CSS classes and design tokens already defined in the project's Tailwind configuration and `globals.css` — no inline styles that introduce new color values or spacing units not present in the existing design system.
3. THE Language_Distribution_Chart and Stack_Detection_Section SHALL implement smooth hover transitions using the existing `transition-minimal` utility class or equivalent already defined in the project.
4. THE Stack_Detection_Section category containers SHALL use `rounded-[4px]` border radius consistent with the `surface-flat` card style used throughout the application.
5. THE Overview_Page SHALL maintain full responsiveness: all new sections SHALL use CSS grid or flexbox layouts that adapt correctly at mobile (`sm`), tablet (`md`), and desktop (`xl`) breakpoints.

---

### Requirement 8: Data Integrity and No Mock Data

**User Story:** As a developer, I want all statistics and stack detections on the Overview page to reflect the actual state of the indexed repository, so that I can trust the information I see.

#### Acceptance Criteria

1. THE Total_Files_Card SHALL derive its value exclusively from a live indexed aggregation query against File_DB for the current repository — no hardcoded counts, no values fabricated at request time, no separate cache layer.
2. THE Language_Distribution_Chart SHALL derive all language counts exclusively from File_DB for the current repository — no estimated or approximated values.
3. THE Smart_Stack_Detector SHALL derive all technology detections exclusively from File_DB columns (`framework_hints`, `imports_list`) and file path matching for the current repository — no hardcoded technology lists per repository.
4. WHEN a repository is re-indexed, THE Total_Files_Card, Language_Distribution_Chart, and Stack_Detection_Section SHALL reflect the updated data on the next page load automatically, because the Overview_Insights_Endpoint reads directly from File_DB and the ingestion pipeline atomically replaces all File rows for the repository.

---

### Requirement 9: Preserve Existing Functionality

**User Story:** As a developer, I want the Overview page redesign to not break any existing features, routes, or components, so that I can continue using all other RepoBrain capabilities without disruption.

#### Acceptance Criteria

1. THE Overview_Page SHALL preserve the existing indexing-in-progress state UI (centered `IndexingStatus` component) without modification.
2. THE Overview_Page SHALL preserve the existing failed-state UI (`RepoRecoveryPanel`) without modification.
3. THE Overview_Page SHALL preserve the existing pending/unknown-state notice without modification.
4. THE Overview_Page SHALL preserve the `SystemSignals` inline bar and its existing data-fetching logic without modification.
5. THE Overview_Page SHALL preserve the `RepoSummaryGrid` component and its existing four stat cards (Branch, Language, Framework, Status) — the Total_Files_Card SHALL be added to this grid, not replace any existing card.
6. THE Overview_Page SHALL NOT modify any route definitions, navigation components, sidebar components, or layout files outside of `apps/web/app/repos/[repoId]/page.tsx` and the new components it introduces.
7. THE API_Base SHALL NOT modify any existing API endpoints; the Overview_Insights_Endpoint SHALL be additive only.

---

### Requirement 10: Scope Boundaries and Non-Goals

**User Story:** As a developer and maintainer, I want the scope of this redesign to be explicitly bounded, so that implementation does not inadvertently touch unrelated systems and introduce regressions.

#### Acceptance Criteria

1. THE implementation SHALL be limited to exactly these four changes: (a) removing the System Health, Graph Coverage, and Knowledge Graph sections from the Overview page; (b) adding the Total_Files_Card; (c) adding the Language_Distribution_Chart; (d) adding the Stack_Detection_Section.
2. THE implementation SHALL NOT refactor, modify, or delete any API endpoints unrelated to the Overview page.
3. THE implementation SHALL NOT rewrite or modify the repository ingestion or indexing architecture — no cache writes, no new pipeline stages, and no modifications to existing ingestion logic are required.
4. THE implementation SHALL NOT redesign or modify the sidebar, top navigation, global theme, or any shared layout component.
5. THE implementation SHALL NOT modify the Graph page, Agents page, Impact page, Files page, or Ask Repo feature.
6. THE implementation SHALL NOT modify any websocket systems, graph traversal logic, or graph builder components.
7. THE implementation SHALL NOT modify app routing configuration.
8. THE implementation SHALL NOT introduce unnecessary abstractions, shared utility layers, or new design system tokens beyond what is required to render the three new Overview sections.
9. THE Stack_Detection_Section SHALL NOT perform any stack inference logic in frontend components — all detection logic SHALL reside in the Smart_Stack_Detector backend service.
10. THE frontend data fetching for the Overview_Insights_Endpoint SHALL use the existing project data-fetching abstraction (React Query / TanStack Query if already installed, or the existing fetch utility pattern used elsewhere in the project) — THE implementation SHALL NOT introduce a second data-fetching architecture or a new global state management layer.
11. THE implementation SHALL use additive components and isolated hooks/services — no existing shared utilities, global state, or architectural patterns SHALL be refactored as part of this feature work.
12. THE implementation SHALL NOT perform architectural cleanup, code style normalization, or unrelated refactors alongside the feature changes — this task is an overview enhancement, not a system rewrite.

---

### Requirement 11: Verification and Testing

**User Story:** As a developer, I want the new Overview page features to be covered by automated tests, so that regressions are caught without requiring manual verification.

#### Acceptance Criteria

1. THE implementation SHALL include unit tests for the Overview_Insights_Endpoint covering: correct aggregation of `totalFiles`, `languages`, and `stack`; correct exclusion of Ignored_Paths; correct response shape.
2. THE implementation SHALL include unit tests for the Smart_Stack_Detector covering: correct technology detection from each supported signal source (package.json, requirements.txt, Dockerfile, etc.); correct deduplication and canonical name resolution; correct assignment of technologies to Stack_Categories.
3. THE implementation SHALL include unit tests verifying that Ignored_Paths (node_modules, .git, dist, build, coverage, temp/cache/generated) are correctly excluded from file counts and language distributions.
4. THE frontend implementation SHALL include component-level tests verifying: skeleton loader renders while data is loading; `"—"` displays when the endpoint fails; `"0"` displays when totalFiles is 0; Language_Distribution_Chart and Stack_Detection_Section do not render on failure or empty repo.
5. THE implementation SHALL NOT rewrite or restructure the existing test architecture — all new tests SHALL follow the existing test file conventions and tooling already present in the project.
