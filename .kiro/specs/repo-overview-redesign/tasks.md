# Implementation Plan: Repo Overview Redesign

## Overview

Surgical enhancement to the Repository Overview page. Removes three low-value sections (System Health, Graph Coverage, Knowledge Graph) and adds three new data-driven sections (Total Files card, Language Distribution chart, Smart Stack Detection). All changes are confined to `apps/web/app/repos/[repoId]/page.tsx`, its directly supporting components, and the new backend service + endpoint.

## Tasks

- [x] 1. Phase 1 — Remove deprecated overview sections from page.tsx
  - [x] 1.1 Remove `SystemHealthPanel` render block from `apps/web/app/repos/[repoId]/page.tsx`
    - Delete the `{analysisReady && <section>…<SystemHealthPanel>…</section>}` block including the Knowledge Graph button and flow nodes text beneath it
    - Remove the `SystemHealthPanel` import statement
    - _Requirements: 1.1, 1.2, 1.3_

  - [x] 1.2 Remove `SystemHealthPanel` render block and its exclusively-owned derived variables
    - Delete the `{analysisReady && <section>…<SystemHealthPanel>…</section>}` block including the Knowledge Graph button and flow nodes text beneath it
    - Remove the `SystemHealthPanel` import statement
    - Remove `getKnowledgeGraph` and `getExecutionFlow` API calls **only if** no variables they produce are still consumed by `SystemSignals` — check each derived variable before deleting
    - Variables to remove (only used by the removed block): `graphData`, `flowData`, `graphStats`, `primaryPath`
    - Variables to **keep** (still consumed by `SystemSignals`): `isSparse`, `totalResolved`, `selectedEntrypoint`, `flowNodes`, `flowConfidence`, `overviewSignals`, `overviewHint`, `overviewHintHref`
    - Keep `getKnowledgeGraph` and `getExecutionFlow` calls if any of their output is still needed for `SystemSignals`
    - _Requirements: 1.1, 1.2, 1.3, 9.4_

  - [x] 1.3 Verify no layout gaps and SystemSignals still renders correctly
    - Confirm `SystemSignals` render is intact with its existing signals, hint, and hintHref props
    - Confirm the page renders without empty gaps or blank containers where the removed sections appeared
    - _Requirements: 1.4, 1.5, 9.4_

- [x] 2. Phase 2 — Backend: OverviewInsightsService
  - [x] 2.1 Create `apps/api/app/services/overview_insights_service.py` with class scaffold
    - Define `IGNORED_PATH_SEGMENTS` list: `/node_modules/`, `/.git/`, `/dist/`, `/build/`, `/coverage/`, `/cache/`, `/generated/`, `/temp/`
    - Define `TECHNOLOGY_MAPPING` dict mapping lowercase tech names to Stack_Categories (`Frontend`, `Backend`, `Infra`, `AI`, `Database`, `DevOps`)
    - Define `CANONICAL_NAME_MAP` dict for deduplication (e.g. `"next"` → `"Next.js"`, `"postgresql"` → `"Postgres"`, `"tailwindcss"` → `"Tailwind"`, `"github-actions"` → `"GitHub Actions"`)
    - Define `OverviewInsightsService.__init__(self, db: Session)` and `get_overview_insights(self, repo_id: str) -> dict` stub
    - _Requirements: 4.3, 4.4, 4.6, 4.14, 5.1_

  - [x] 2.2 Implement `_count_files` method
    - `SELECT COUNT(*) FROM files WHERE repository_id=? AND is_generated=false AND is_vendor=false` plus `NOT (path LIKE '%/node_modules/%' OR …)` filter for all `IGNORED_PATH_SEGMENTS`
    - Use SQLAlchemy `or_` to build the ignored-paths exclusion filter
    - Return integer ≥ 0
    - _Requirements: 2.2, 2.6, 8.1_

  - [x] 2.3 Implement `_get_language_distribution` method
    - `SELECT language, COUNT(*) as count FROM files WHERE repository_id=? AND language IS NOT NULL AND language != '' AND is_generated=false AND is_vendor=false AND <ignored_paths_filter> GROUP BY language ORDER BY count DESC, language ASC`
    - Cap results at 12; aggregate all remaining languages into a single `{"name": "Other", "count": <sum>}` entry appended at the end
    - Return `list[dict]` with `name` and `count` keys
    - _Requirements: 3.3, 3.12, 5.2, 5.8_

  - [x] 2.4 Implement `_detect_stack` method
    - Query `File.framework_hints`, `File.imports_list`, and `File.path` for the repo
    - Parse comma-separated `framework_hints` and `imports_list` strings into individual tokens; lowercase each token before lookup
    - Match config file basenames (`package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, `docker-compose.yml`, `package-lock.json`, `yarn.lock`, `poetry.lock`, `next.config.js`, `vite.config.ts`, `tailwind.config.js`) against `TECHNOLOGY_MAPPING`
    - Apply `CANONICAL_NAME_MAP` to resolve aliases; deduplicate within each category
    - Sort each category's technology list alphabetically
    - Return dict with only non-empty category keys
    - _Requirements: 4.3, 4.4, 4.6, 4.7, 4.14, 5.9_

- [x] 3. Phase 3 — Backend: overview-insights endpoint
  - [x] 3.1 Add `GET /{repo_id}/overview-insights` route to `apps/api/app/api/v1/repos.py`
    - Import `OverviewInsightsService` from the new service module
    - Add handler: look up repo via `RepositoryService.get_repository(repo_id)`; raise `HTTPException(status_code=404)` if not found
    - Instantiate `OverviewInsightsService(db)` and call `get_overview_insights(repo_id)`
    - Wrap in try/except; on any exception log the error and return graceful fallback `{"totalFiles": 0, "languages": [], "stack": {}}`
    - _Requirements: 5.1, 5.2, 5.3, 5.6, 9.7_

  - [x] 3.2 Checkpoint — verify backend compiles and endpoint is reachable
    - Ensure all tests pass, ask the user if questions arise.

- [x] 4. Phase 4 — Frontend: types and API client
  - [x] 4.1 Add `OverviewInsights` type to `apps/web/lib/types.ts`
    - ```typescript
      export type OverviewInsights = {
        totalFiles: number;
        languages: Array<{ name: string; count: number }>;
        stack: Record<string, string[]>;
      };
      ```
    - _Requirements: 5.2, 10.4_

  - [x] 4.2 Add `getOverviewInsights` function to `apps/web/lib/api.ts`
    - Import `OverviewInsights` from `types.ts`
    - Implement using the existing `safeFetch` abstraction: `safeFetch('/repos/${repoId}/overview-insights', { cache: 'no-store' }, null, 8000)`
    - Return type: `Promise<OverviewInsights | null>`
    - _Requirements: 5.1, 5.4, 10.10_

- [x] 5. Phase 5 — Frontend: RepoSummaryGrid Total Files card
  - [x] 5.1 Add `overviewInsights` prop and Total Files card to `apps/web/components/repo/RepoSummaryGrid.tsx`
    - Add `overviewInsights?: OverviewInsights | null` to the component's Props type
    - Append a 5th item to the stat cards array: `{ label: "Total Files", value: overviewInsights?.totalFiles != null ? String(overviewInsights.totalFiles) : "—" }`
    - Show `"0"` when `totalFiles === 0`; show `"—"` when `overviewInsights` is null/undefined or `totalFiles` is absent
    - Match existing card style exactly: `text-[10px] font-bold uppercase tracking-widest text-tertiary` label, `text-body font-bold` value, same border radius, dark background, hover behavior
    - _Requirements: 2.1, 2.3, 2.5, 6.4, 6.8_

  - [x] 5.2 Update grid column count in `RepoSummaryGrid`
    - Change grid class to `xl:grid-cols-5` when `overviewInsights` is provided, `xl:grid-cols-4` otherwise (using `cn()`)
    - Verify no layout shift at `sm`, `md`, and `xl` breakpoints
    - _Requirements: 2.4, 7.5_

- [x] 6. Phase 6 — Frontend: LanguageDistributionChart component
  - [x] 6.1 Create `apps/web/components/repo/LanguageDistributionChart.tsx`
    - Mark as `"use client"`
    - Props: `{ languages: Array<{ name: string; count: number }> | null }`
    - Return `null` immediately if `languages` is null, empty, or all counts are 0
    - Wrap chart in a `surface-flat p-6 rounded-[4px]` container with a fixed `h-48` inner chart area to prevent layout shift
    - Compute `maxCount = Math.max(...languages.map(l => l.count))`; set each bar's height as `(count / maxCount) * 100%`
    - Render language name below each bar and file count above/inside each bar
    - Apply `transition-minimal` on bar hover; use `bg-accent/40` → `bg-accent/60` on hover
    - Add `title` attribute on each bar element for tooltip: `"{name}: {count} files"`
    - Use `flex items-end gap-2 overflow-x-auto` for the bar row; each bar column uses `flex-1 min-w-[60px]`
    - Truncate long language names with `truncate`
    - _Requirements: 3.1, 3.2, 3.4, 3.5, 3.6, 3.7, 3.9, 6.5, 6.6, 7.2, 7.3_

  - [x] 6.2 Add skeleton loader to `LanguageDistributionChart`
    - Accept `languages: Array<{name: string; count: number}> | undefined | null` as the prop type
    - When `languages === undefined` (loading state), render `<Skeleton className="h-48 w-full rounded-[4px]" />` at the same fixed height
    - When `languages === null` or `languages.length === 0` (failed or empty), return `null` — no render, no skeleton
    - No layout shift when data arrives
    - _Requirements: 3.8, 6.1, 6.2_

- [x] 7. Phase 7 — Frontend: StackDetectionSection component
  - [x] 7.1 Create `apps/web/components/repo/StackDetectionSection.tsx`
    - Mark as `"use client"`
    - Props: `{ stack: Record<string, string[]> | null }`
    - Return `null` immediately if `stack` is null or `Object.keys(stack).length === 0`
    - Render a `space-y-4` wrapper with an `h3` heading "Smart Stack Detection"
    - Render one `surface-flat p-4 rounded-[4px] relative` container per non-empty category in a `grid gap-4 sm:grid-cols-2` layout
    - Inside each container: category label (`text-[11px] font-bold uppercase tracking-widest text-tertiary`), tech list (`font-mono text-[13px]`), and a copy button positioned `absolute top-3 right-3`
    - _Requirements: 4.1, 4.2, 4.8, 4.11, 7.1, 7.2, 7.4_

  - [x] 7.2 Implement copy button with 1500ms feedback in `StackDetectionSection`
    - Use `useState<string | null>(null)` for `copiedCategory`
    - On click: call `navigator.clipboard.writeText(\`${category}:\n${techs.join('\n')}\`)`, set `copiedCategory`, clear after 1500ms via `setTimeout`
    - Show `<Check size={14} className="text-success" />` while copied, `<Copy size={14} className="text-muted" />` otherwise (import from `lucide-react`)
    - Add `aria-label={\`Copy ${category} stack\`}` to the button
    - Add `focus:outline-none focus:ring-2 focus:ring-info` for visible focus ring; button must be reachable and activatable via Tab and Enter/Space
    - _Requirements: 4.9, 4.10, 4.15_

  - [x] 7.3 Add skeleton loader to `StackDetectionSection`
    - Accept `stack: Record<string, string[]> | undefined | null` as the prop type
    - When `stack === undefined` (loading state), render a skeleton grid of 2–3 placeholder containers matching the expected category container dimensions
    - When `stack === null` or `Object.keys(stack).length === 0` (failed or empty), return `null` — no render, no skeleton
    - No layout shift when data arrives
    - _Requirements: 4.12, 6.1, 6.2_

- [x] 8. Phase 8 — Frontend: Wire up Overview page
  - [x] 8.1 Add `getOverviewInsights` call to `apps/web/app/repos/[repoId]/page.tsx`
    - Import `getOverviewInsights` from `lib/api.ts` and `OverviewInsights` from `lib/types.ts`
    - Call `getOverviewInsights(repoId)` after `getRepository`; assign result to `overviewInsights` (type `OverviewInsights | null`)
    - The call must be graceful — a null return must not throw or crash the page
    - _Requirements: 5.1, 6.3, 6.7, 9.4_

  - [x] 8.2 Pass `overviewInsights` to `RepoSummaryGrid` and render new sections
    - Pass `overviewInsights={overviewInsights}` to the existing `<RepoSummaryGrid>` render
    - Below `RepoSummaryGrid`, add `{overviewInsights && (<section><LanguageDistributionChart languages={overviewInsights.languages} /></section>)}`
    - Below that, add `{overviewInsights && (<section><StackDetectionSection stack={overviewInsights.stack} /></section>)}`
    - Import `LanguageDistributionChart` and `StackDetectionSection`
    - Maintain `space-y-6` spacing between all sections
    - _Requirements: 3.1, 4.1, 6.3, 6.5, 6.6, 7.1, 9.5_

  - [x] 8.3 Checkpoint — verify full page renders correctly end-to-end
    - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Phase 9 — Backend tests
  - [x] 9.1 Create `apps/api/tests/test_overview_insights.py` with test setup
    - Use existing `conftest.py` (SQLite in-memory, `TestClient`)
    - Write a `create_test_repo_with_files` helper that seeds a `Repository` row and a list of `File` rows with configurable `path`, `language`, `is_generated`, `is_vendor`, `framework_hints`, `imports_list`
    - Follow existing pytest conventions in the project
    - _Requirements: 11.1, 11.5_

  - [x] 9.2 Write test: endpoint success — correct response shape and status 200
    - Seed a repo with several files; call `GET /api/v1/repos/{repo_id}/overview-insights`
    - Assert `status_code == 200`, response contains `totalFiles`, `languages`, `stack` keys
    - Assert `languages` is sorted descending by count
    - _Requirements: 5.1, 5.2, 11.1_

  - [x] 9.3 Write test: empty repo returns graceful zero response
    - Seed a repo with no files; assert response is `{"totalFiles": 0, "languages": [], "stack": {}}`
    - _Requirements: 5.6, 6.8, 11.1_

  - [x] 9.4 Write test: ignored paths are excluded from file count and language distribution
    - Seed files with paths containing `node_modules`, `.git`, `dist`, `build`, `coverage`, `generated`, `temp`
    - Assert those files are excluded from `totalFiles` and do not appear in `languages`
    - _Requirements: 2.2, 3.3, 11.3_

  - [x] 9.5 Write test: `is_generated=true` and `is_vendor=true` files are excluded
    - Seed files with `is_generated=True` and `is_vendor=True`; assert they are excluded from `totalFiles` and `languages`
    - _Requirements: 2.2, 3.3, 11.3_

  - [x] 9.6 Write test: language distribution top-12 cap with "Other" aggregation
    - Seed a repo with 15 distinct languages; assert response `languages` has exactly 13 entries (top 12 + "Other")
    - Assert "Other" count equals the sum of the 3 excluded languages
    - _Requirements: 3.12, 11.1_

  - [x] 9.7 Write test: language distribution sorting — descending by count, alphabetical tiebreak
    - Seed languages with equal counts; assert alphabetical ordering among ties
    - _Requirements: 5.8, 11.1_

  - [x] 9.8 Write test: stack detection deduplication and canonical name resolution
    - Seed files with `framework_hints` containing both `"next"` and `"next.js"`; assert response stack contains only `"Next.js"` once
    - Seed files with `"postgresql"` and `"postgres"`; assert only `"Postgres"` appears
    - _Requirements: 4.14, 11.2_

  - [x] 9.9 Write test: stack detection alphabetical sort per category
    - Seed files producing multiple technologies in one category; assert they appear alphabetically in the response
    - _Requirements: 5.9, 11.2_

  - [x] 9.10 Write test: 404 for unknown repository
    - Call endpoint with a non-existent `repo_id`; assert `status_code == 404`
    - _Requirements: 5.1, 11.1_

- [x] 10. Final checkpoint — Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- **SystemSignals is preserved** — task 1.2 removes only variables exclusively owned by the removed SystemHealthPanel block. `SystemSignals`, its render, its import, and all variables it consumes (`overviewSignals`, `overviewHint`, `overviewHintHref`, `isSparse`, etc.) are kept intact.
- **No cache layer** — the `overview-insights` endpoint reads directly from File_DB via indexed aggregation queries. No `Overview_Insights_Cache`, no ingestion-time writes, no invalidation logic.
- **All Phase 9 tests are mandatory** — tests for endpoint shape, ignored paths, generated/vendor exclusion, stack deduplication, empty repo, and sorting are required, not optional.
- Each task references specific requirements for traceability
- Phases 1–8 follow the implementation order defined in the design document
- Phase 9 backend tests use the existing pytest + SQLite in-memory setup from `conftest.py`
- No new libraries are introduced — the implementation uses existing Tailwind, `lucide-react`, and `safeFetch`
- All new frontend components are isolated client components; no existing shared utilities are modified
- The `LanguageDistributionChart` uses a custom Tailwind bar chart (no chart library installed in the project)
