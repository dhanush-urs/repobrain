# Design Document

## Overview

This design implements a surgical enhancement to the Repository Overview page in RepoBrain. The implementation is **additive and isolated** — it removes three low-value sections (System Health, Graph Coverage, Knowledge Graph) and adds three new data-driven sections (Total Files card, Language Distribution chart, Smart Stack Detection). All changes are confined to the Overview page and its directly supporting backend services. No existing routes, APIs, graph engine, websocket systems, or other pages are modified.

**Core principle**: Minimal surface-area modification. The implementation uses existing patterns, existing UI primitives, and existing data-fetching abstractions. No new libraries, no architectural rewrites, no global refactors.

---

## Backend Design

### 1. New Service: `OverviewInsightsService`

**File**: `apps/api/app/services/overview_insights_service.py`

**Purpose**: Compute overview insights (file count, language distribution, stack detection) from indexed repository data.

**Key methods**:

```python
class OverviewInsightsService:
    def __init__(self, db: Session):
        self.db = db
    
    def get_overview_insights(self, repo_id: str) -> dict:
        """
        Aggregate overview insights for a repository.
        Returns: {totalFiles, languages, stack}
        """
        total_files = self._count_files(repo_id)
        languages = self._get_language_distribution(repo_id)
        stack = self._detect_stack(repo_id)
        
        return {
            "totalFiles": total_files,
            "languages": languages,
            "stack": stack,
        }
    
    def _count_files(self, repo_id: str) -> int:
        """Count non-ignored, non-generated, non-vendor files."""
        # SQL: SELECT COUNT(*) FROM files WHERE repository_id=? 
        #      AND is_generated=false AND is_vendor=false 
        #      AND NOT (path LIKE '%/node_modules/%' OR path LIKE '%/.git/%' ...)
    
    def _get_language_distribution(self, repo_id: str) -> list[dict]:
        """
        Return top 12 languages by file count, aggregate remainder into "Other".
        Sorted descending by count, alphabetical tiebreak.
        """
        # SQL: SELECT language, COUNT(*) as count FROM files 
        #      WHERE repository_id=? AND language IS NOT NULL AND language != ''
        #      AND is_generated=false AND is_vendor=false
        #      AND NOT (path LIKE '%/node_modules/%' ...)
        #      GROUP BY language ORDER BY count DESC, language ASC
        # Cap at 12, aggregate remainder
    
    def _detect_stack(self, repo_id: str) -> dict[str, list[str]]:
        """
        Detect technology stack from framework_hints, imports_list, and config file paths.
        Returns: {Frontend: [...], Backend: [...], Infra: [...], AI: [...], Database: [...], DevOps: [...]}
        Only non-empty categories are included.
        """
        # 1. Query files for framework_hints, imports_list, path
        # 2. Parse hints/imports (comma-separated strings)
        # 3. Match against TECHNOLOGY_MAPPING (tech name → category)
        # 4. Apply CANONICAL_NAME_MAP for deduplication
        # 5. Sort each category alphabetically
        # 6. Return only non-empty categories
```

**Ignored_Paths SQL filter**:
```python
IGNORED_PATH_SEGMENTS = [
    '/node_modules/', '/.git/', '/dist/', '/build/', 
    '/coverage/', '/cache/', '/generated/', '/temp/'
]

def _build_ignored_paths_filter():
    """Build SQLAlchemy filter for ignored paths."""
    from sqlalchemy import or_
    return or_(*[File.path.contains(seg) for seg in IGNORED_PATH_SEGMENTS])
```

**Technology classification mapping** (excerpt):
```python
TECHNOLOGY_MAPPING = {
    # Frontend
    "react": "Frontend", "next.js": "Frontend", "next": "Frontend",
    "vue": "Frontend", "angular": "Frontend", "svelte": "Frontend",
    "tailwind": "Frontend", "tailwindcss": "Frontend",
    
    # Backend
    "fastapi": "Backend", "django": "Backend", "flask": "Backend",
    "express": "Backend", "nestjs": "Backend",
    "sqlalchemy": "Backend", "prisma": "Backend",
    
    # Infra
    "docker": "Infra", "kubernetes": "Infra", "k8s": "Infra",
    "nginx": "Infra", "redis": "Infra",
    
    # AI
    "langchain": "AI", "openai": "AI", "anthropic": "AI",
    "transformers": "AI", "pytorch": "AI", "tensorflow": "AI",
    
    # Database
    "postgres": "Database", "postgresql": "Database",
    "mysql": "Database", "mongodb": "Database", "sqlite": "Database",
    
    # DevOps
    "github-actions": "DevOps", "gitlab-ci": "DevOps",
    "jenkins": "DevOps", "terraform": "DevOps",
}

CANONICAL_NAME_MAP = {
    "next": "Next.js",
    "postgresql": "Postgres",
    "postgres": "Postgres",
    "tailwindcss": "Tailwind",
    "github-actions": "GitHub Actions",
    # ... more mappings
}
```

**Detection sources**:
1. `File.framework_hints` — comma-separated hints set during parse (e.g., "react,next.js,tailwind")
2. `File.imports_list` — comma-separated imports (e.g., "fastapi,sqlalchemy,pydantic")
3. `File.path` — match config file names (e.g., `package.json`, `requirements.txt`, `Dockerfile`, `docker-compose.yml`, `next.config.js`, `tailwind.config.js`)

**Confidence/source metadata**: Computed internally for ranking but NOT included in response. Frontend receives only normalized technology name strings.

---

### 2. New Endpoint: `GET /api/v1/repos/{repo_id}/overview-insights`

**File**: `apps/api/app/api/v1/repos.py`

**Handler**:
```python
@router.get("/{repo_id}/overview-insights")
def get_overview_insights(repo_id: str, db: Session = Depends(get_db)):
    """
    Return aggregated overview insights for a repository.
    
    Response shape:
    {
      "totalFiles": 421,
      "languages": [
        {"name": "Python", "count": 120},
        {"name": "TypeScript", "count": 85}
      ],
      "stack": {
        "Frontend": ["Next.js", "React", "Tailwind"],
        "Backend": ["FastAPI", "SQLAlchemy"],
        "Infra": ["Docker", "Postgres"]
      }
    }
    
    - Serves data from live File_DB queries (no separate cache)
    - Response time: <500ms for repos with ≤10k files
    - Graceful empty response for un-indexed repos
    """
    repository_service = RepositoryService(db)
    repo = repository_service.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repository not found")
    
    try:
        insights_service = OverviewInsightsService(db)
        insights = insights_service.get_overview_insights(repo_id)
        return insights
    except Exception as e:
        logger.error(f"get_overview_insights failed: {e}", exc_info=True)
        # Graceful fallback for empty/un-indexed repos
        return {"totalFiles": 0, "languages": [], "stack": {}}
```

**No new DB table or column needed** — the endpoint queries File_DB directly with indexed queries on `repository_id`. No separate cache layer, no ingestion-time cache writes, no cache invalidation logic. The existing atomic swap in `ingest_file_inventory` (delete all old files → insert new batch) already ensures data consistency: after a reindex, the next request to the endpoint automatically reads the current File_DB state.

---

## Frontend Design

### 1. Overview Page Changes

**File**: `apps/web/app/repos/[repoId]/page.tsx`

**Removals**:
1. Remove the entire `SystemHealthPanel` section block (the `{analysisReady && <section>…<SystemHealthPanel>…</section>}` block including the Knowledge Graph button and flow nodes text beneath it)
2. Remove the `SystemHealthPanel` import statement
3. Remove `getKnowledgeGraph` and `getExecutionFlow` calls and their derived variables that are **only** used by the removed SystemHealthPanel block: `graphData`, `flowData`, `graphStats`, `primaryPath`, `selectedEntrypoint`, `flowNodes`, `flowConfidence`
4. **KEEP** `getKnowledgeGraph`, `getExecutionFlow`, and the variables still consumed by `SystemSignals`: `isSparse`, `totalResolved`, `overviewSignals`, `overviewHint`, `overviewHintHref` — these feed the preserved `SystemSignals` render

**Preserved (do not touch)**:
- `SystemSignals` render and its import — **must remain intact**
- `overviewSignals` array construction (built from `isSparse`, `selectedEntrypoint`, `flowNodes`, `flowConfidence`)
- `overviewHint` and `overviewHintHref` (built from `isSparse`)
- `getKnowledgeGraph` and `getExecutionFlow` calls (still needed for SystemSignals data)
- All existing data-fetching logic for SystemSignals

**Additions**:
1. Add `getOverviewInsights(repoId)` call after `getRepository` (graceful, returns `null` on error)
2. Pass `overviewInsights` to `RepoSummaryGrid` as a prop
3. Add `<LanguageDistributionChart languages={overviewInsights?.languages ?? null} />` below `RepoSummaryGrid`
4. Add `<StackDetectionSection stack={overviewInsights?.stack ?? null} />` below `LanguageDistributionChart`

**Updated structure**:
```tsx
// ... existing header ...

{/* PRESERVED: SystemSignals — data-fetching logic and render unchanged */}
{analysisReady && (
  <SystemSignals
    signals={overviewSignals}
    hint={overviewHint}
    hintHref={overviewHintHref}
  />
)}

{/* REMOVED: SystemHealthPanel section (was here) */}

{/* Failed state */}
{!analysisReady && readiness === "failed" && (
  <section>
    <RepoRecoveryPanel repoId={repoId} repoStatus={repo.status} autoHeal={true} />
  </section>
)}

{/* Pending / unknown state */}
{!analysisReady && readiness !== "failed" && readiness !== "in_progress" && (
  <section>
    {/* ... existing pending notice ... */}
  </section>
)}

{/* Repo Signals Grid */}
<section>
  <RepoSummaryGrid repo={repo} overviewInsights={overviewInsights} />
</section>

{/* NEW: Language Distribution */}
{overviewInsights && (
  <section>
    <LanguageDistributionChart languages={overviewInsights.languages} />
  </section>
)}

{/* NEW: Stack Detection */}
{overviewInsights && (
  <section>
    <StackDetectionSection stack={overviewInsights.stack} />
  </section>
)}
```

---

### 2. RepoSummaryGrid Enhancement

**File**: `apps/web/components/repo/RepoSummaryGrid.tsx`

**Changes**:
1. Add `overviewInsights?: OverviewInsights | null` prop
2. Add a 5th card: "Total Files"
   - Label: `"Total Files"`
   - Value: `overviewInsights?.totalFiles ?? "—"`
   - Show `"—"` if insights unavailable or error
   - Show `"0"` if `totalFiles === 0` (empty repo)
3. Update grid: `xl:grid-cols-5` when insights available, `xl:grid-cols-4` otherwise
4. Add skeleton card while loading (same dimensions as other cards)

**Implementation**:
```tsx
type Props = {
  repo: Repository;
  overviewInsights?: OverviewInsights | null;
};

export function RepoSummaryGrid({ repo, overviewInsights }: Props) {
  const items = [
    { label: "Branch", value: repo.default_branch || "—" },
    { label: "Language", value: repo.primary_language || "Unknown" },
    { label: "Framework", value: sanitizeFramework(repo.framework) },
    { label: "Status", value: repo.status || "Unknown" },
    { 
      label: "Total Files", 
      value: overviewInsights?.totalFiles != null 
        ? String(overviewInsights.totalFiles) 
        : "—" 
    },
  ];

  return (
    <div className="space-y-3">
      <div className={cn(
        "grid gap-4 sm:grid-cols-2",
        overviewInsights ? "xl:grid-cols-5" : "xl:grid-cols-4"
      )}>
        {items.map((item) => (
          <Card key={item.label}>
            {/* ... existing card content ... */}
          </Card>
        ))}
      </div>
      {/* ... existing languages section ... */}
    </div>
  );
}
```

---

### 3. LanguageDistributionChart Component

**File**: `apps/web/components/repo/LanguageDistributionChart.tsx` (new)

**Type**: Client Component (`"use client"`)

**Props**:
```tsx
type Props = {
  languages: Array<{ name: string; count: number }> | null;
};
```

**Behavior**:
- Does NOT render if `languages` is `null`, empty, or all counts are 0
- Renders a custom vertical bar chart using plain Tailwind (no chart library)
- Fixed height container (`h-48`) to prevent layout shift
- Each bar: relative height based on `(count / maxCount) * 100%`
- Language name below each bar, file count above/inside each bar
- Hover tooltip: simple CSS-only tooltip or React state tooltip
- Responsive: adapts to container width, no horizontal overflow

**Implementation approach**:
```tsx
"use client";

export function LanguageDistributionChart({ languages }: Props) {
  if (!languages || languages.length === 0) return null;
  
  const maxCount = Math.max(...languages.map(l => l.count));
  
  return (
    <div className="surface-flat p-6 rounded-[4px]">
      <h3 className="text-section mb-4">Language Distribution</h3>
      <div className="h-48 flex items-end gap-2 overflow-x-auto">
        {languages.map((lang) => {
          const heightPercent = (lang.count / maxCount) * 100;
          return (
            <div key={lang.name} className="flex-1 min-w-[60px] flex flex-col items-center gap-2">
              <span className="text-meta text-muted">{lang.count}</span>
              <div 
                className="w-full bg-accent/40 rounded-t transition-minimal hover:bg-accent/60"
                style={{ height: `${heightPercent}%` }}
                title={`${lang.name}: ${lang.count} files`}
              />
              <span className="text-meta text-muted truncate w-full text-center">{lang.name}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
```

---

### 4. StackDetectionSection Component

**File**: `apps/web/components/repo/StackDetectionSection.tsx` (new)

**Type**: Client Component (`"use client"`)

**Props**:
```tsx
type Props = {
  stack: Record<string, string[]> | null;
};
```

**Behavior**:
- Does NOT render if `stack` is `null` or empty (all categories empty)
- Renders one dark rounded container per non-empty category
- Monospace font for technology names
- Copy button per category:
  - Copies formatted text to clipboard: `"Frontend:\nReact\nNext.js\nTailwind"`
  - Shows "Copied" feedback for 1500ms
  - Keyboard-navigable (Tab + Enter/Space)
  - `aria-label="Copy {Category} stack"`
  - Visible focus ring

**Implementation approach**:
```tsx
"use client";

import { useState } from "react";
import { Copy, Check } from "lucide-react";

export function StackDetectionSection({ stack }: Props) {
  if (!stack || Object.keys(stack).length === 0) return null;
  
  const [copiedCategory, setCopiedCategory] = useState<string | null>(null);
  
  const handleCopy = (category: string, techs: string[]) => {
    const text = `${category}:\n${techs.join('\n')}`;
    navigator.clipboard.writeText(text);
    setCopiedCategory(category);
    setTimeout(() => setCopiedCategory(null), 1500);
  };
  
  return (
    <div className="space-y-4">
      <h3 className="text-section">Smart Stack Detection</h3>
      <div className="grid gap-4 sm:grid-cols-2">
        {Object.entries(stack).map(([category, techs]) => (
          <div key={category} className="surface-flat p-4 rounded-[4px] relative">
            <button
              onClick={() => handleCopy(category, techs)}
              aria-label={`Copy ${category} stack`}
              className="absolute top-3 right-3 p-1.5 rounded hover:bg-accent transition-minimal focus:outline-none focus:ring-2 focus:ring-info"
            >
              {copiedCategory === category ? (
                <Check size={14} className="text-success" />
              ) : (
                <Copy size={14} className="text-muted" />
              )}
            </button>
            <h4 className="text-[11px] font-bold uppercase tracking-widest text-tertiary mb-3">
              {category}
            </h4>
            <ul className="space-y-1 font-mono text-[13px] text-foreground">
              {techs.map((tech) => (
                <li key={tech}>{tech}</li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
```

---

### 5. API Client Function

**File**: `apps/web/lib/api.ts`

**New function**:
```typescript
export type OverviewInsights = {
  totalFiles: number;
  languages: Array<{ name: string; count: number }>;
  stack: Record<string, string[]>;
};

export async function getOverviewInsights(repoId: string): Promise<OverviewInsights | null> {
  return safeFetch(
    `/repos/${repoId}/overview-insights`,
    { cache: "no-store" },
    null,
    8000,
  );
}
```

**Type definition**:

**File**: `apps/web/lib/types.ts`

```typescript
export type OverviewInsights = {
  totalFiles: number;
  languages: Array<{ name: string; count: number }>;
  stack: Record<string, string[]>;
};
```

---

## Loading and Failure States

### Loading States

**State contract** (used consistently across all new components and the page):
- `undefined` → **loading** — data fetch is in-flight; show skeleton
- `null` → **failed/unavailable** — endpoint returned an error or network failure; show fallback (`"—"`, no render)
- `[]` / `{}` / `0` → **valid empty repository state** — repo is indexed but has no files/languages/stack; show `"0"`, no chart/stack render

1. **Overview page initial load** (Server Component — data is fetched before render):
   - `getOverviewInsights` is called server-side; the page receives `OverviewInsights | null`
   - If the fetch succeeds: `overviewInsights` is the full object (never `undefined` in the server component)
   - If the fetch fails: `overviewInsights` is `null` → Total Files shows `"—"`, chart and stack do not render

2. **Component prop contracts**:
   - `RepoSummaryGrid`: `overviewInsights?: OverviewInsights | null` — `undefined` = not yet passed (skeleton), `null` = failed
   - `LanguageDistributionChart`: `languages: Array<{name: string; count: number}> | undefined | null` — `undefined` = skeleton, `null` or `[]` = do not render
   - `StackDetectionSection`: `stack: Record<string, string[]> | undefined | null` — `undefined` = skeleton, `null` or `{}` = do not render

3. **Skeleton loaders**:
   - Total Files card: skeleton card of same dimensions when `overviewInsights === undefined`
   - Language chart: `<Skeleton className="h-48 w-full rounded-[4px]" />` when `languages === undefined`
   - Stack section: skeleton grid of 2–3 placeholder containers when `stack === undefined`
   - All skeletons have fixed dimensions matching their loaded counterparts — no layout shift

### Failure States

1. **Endpoint returns error** (non-2xx or network failure):
   - `safeFetch` returns `null` (its fallback value)
   - `overviewInsights === null` → Total Files card shows `"—"`, language chart does not render, stack section does not render
   - **Page does not crash** — all other sections (header, SystemSignals, RepoSummaryGrid existing cards, RepoRecoveryPanel) render normally

2. **Empty repository** (`totalFiles === 0`, `languages === []`, `stack === {}`):
   - `overviewInsights` is a valid object (not null) — the endpoint returned successfully
   - Total Files card shows `"0"` (not `"—"` — `"—"` is reserved for error/unavailable)
   - Language chart does not render (empty array check)
   - Stack section does not render (empty object check)

3. **Partial data** (e.g., files exist but no stack detected):
   - Total Files card shows the count
   - Language chart renders if `languages.length > 0`
   - Stack section does not render if `Object.keys(stack).length === 0`

---

## Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────┐
│ User navigates to /repos/[repoId]                           │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ Overview Page (Server Component)                            │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ 1. getRepository(repoId)                                │ │
│ │    → returns Repository | null                          │ │
│ │                                                          │ │
│ │ 2. getOverviewInsights(repoId)                          │ │
│ │    → safeFetch('/repos/{id}/overview-insights')         │ │
│ │    → returns OverviewInsights | null                    │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ Backend: GET /api/v1/repos/{repo_id}/overview-insights     │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ OverviewInsightsService.get_overview_insights()         │ │
│ │ ┌─────────────────────────────────────────────────────┐ │ │
│ │ │ 1. _count_files(repo_id)                            │ │ │
│ │ │    → SELECT COUNT(*) FROM files WHERE ...           │ │ │
│ │ │                                                      │ │ │
│ │ │ 2. _get_language_distribution(repo_id)              │ │ │
│ │ │    → SELECT language, COUNT(*) ... GROUP BY ...     │ │ │
│ │ │    → Top 12, aggregate remainder into "Other"       │ │ │
│ │ │                                                      │ │ │
│ │ │ 3. _detect_stack(repo_id)                           │ │ │
│ │ │    → Query framework_hints, imports_list, path      │ │ │
│ │ │    → Apply TECHNOLOGY_MAPPING                       │ │ │
│ │ │    → Apply CANONICAL_NAME_MAP (deduplication)       │ │ │
│ │ │    → Sort alphabetically per category               │ │ │
│ │ └─────────────────────────────────────────────────────┘ │ │
│ │                                                          │ │
│ │ Returns: {totalFiles, languages, stack}                 │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│ Frontend Rendering                                          │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ RepoSummaryGrid                                         │ │
│ │   → Renders 5 cards (Branch, Language, Framework,      │ │
│ │      Status, Total Files)                               │ │
│ │   → Total Files value from overviewInsights.totalFiles  │ │
│ │                                                          │ │
│ │ LanguageDistributionChart (Client Component)            │ │
│ │   → Renders if languages array is non-empty             │ │
│ │   → Custom Tailwind vertical bar chart                  │ │
│ │                                                          │ │
│ │ StackDetectionSection (Client Component)                │ │
│ │   → Renders if stack object is non-empty                │ │
│ │   → Copy button per category with feedback              │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────┘
```

---

## Testing Plan

### Backend Tests

**File**: `apps/api/tests/test_overview_insights.py` (new)

**Test cases**:
1. `test_overview_insights_endpoint_success` — verify response shape, status 200
2. `test_overview_insights_empty_repo` — verify `{totalFiles: 0, languages: [], stack: {}}`
3. `test_overview_insights_ignored_paths_excluded` — verify node_modules, .git, dist, build excluded
4. `test_overview_insights_generated_vendor_excluded` — verify `is_generated=true`, `is_vendor=true` excluded
5. `test_language_distribution_top_12_cap` — verify >12 languages aggregated into "Other"
6. `test_language_distribution_sorting` — verify descending by count, alphabetical tiebreak
7. `test_stack_detection_deduplication` — verify "Next" + "Next.js" → "Next.js"
8. `test_stack_detection_alphabetical_sort` — verify technologies sorted alphabetically per category
9. `test_overview_insights_repo_not_found` — verify 404 response

**Test setup**:
- Use existing `conftest.py` (SQLite in-memory, TestClient)
- Seed test data: create Repository, insert File rows with various languages, framework_hints, imports_list
- Follow existing test patterns (pytest, assert response.status_code, assert response.json())

### Frontend Tests

**Note**: No test framework currently installed in `apps/web`. Tests will follow existing conventions if/when a test runner is added (likely Jest + React Testing Library).

**Planned test cases** (for future implementation):
1. `LanguageDistributionChart` — renders bars correctly, does not render when languages is null/empty
2. `StackDetectionSection` — renders categories, copy button works, does not render when stack is null/empty
3. `RepoSummaryGrid` — renders 5 cards when overviewInsights provided, shows "—" when null
4. Overview page — removes SystemHealthPanel, renders new sections

---

## Files to Create/Modify

### Backend

**New files**:
1. `apps/api/app/services/overview_insights_service.py` — OverviewInsightsService class with file count, language distribution, stack detection logic
2. `apps/api/tests/test_overview_insights.py` — unit tests for overview-insights endpoint

**Modified files**:
1. `apps/api/app/api/v1/repos.py` — add `GET /{repo_id}/overview-insights` endpoint handler

### Frontend

**New files**:
1. `apps/web/components/repo/LanguageDistributionChart.tsx` — client component rendering custom Tailwind bar chart
2. `apps/web/components/repo/StackDetectionSection.tsx` — client component rendering stack categories with copy buttons

**Modified files**:
1. `apps/web/app/repos/[repoId]/page.tsx` — remove SystemHealthPanel/graph/flow sections, add getOverviewInsights call, render new components
2. `apps/web/components/repo/RepoSummaryGrid.tsx` — add overviewInsights prop, add Total Files card, update grid columns
3. `apps/web/lib/api.ts` — add getOverviewInsights function
4. `apps/web/lib/types.ts` — add OverviewInsights type

---

## Implementation Notes

1. **SystemSignals preserved intentionally** — the `SystemSignals` render and its data-fetching logic (`getKnowledgeGraph`, `getExecutionFlow`, `overviewSignals`, `overviewHint`, `overviewHintHref`) are kept exactly as-is. Only `SystemHealthPanel` and the Knowledge Graph/flow nodes text block beneath it are removed.
2. **No new cache layer introduced** — the `overview-insights` endpoint reads directly from File_DB via indexed aggregation queries. There is no `Overview_Insights_Cache`, no ingestion-time cache write, and no cache invalidation logic.
3. **Direct File_DB aggregation** — all three data points (file count, language distribution, stack detection) are computed from live `SELECT` queries against the `files` table, filtered by `repository_id`. Response time is <500ms for ≤10k files due to the existing index on `repository_id`.
4. **No new database migrations needed** — all data is computed from existing `File` table columns (`path`, `language`, `is_generated`, `is_vendor`, `framework_hints`, `imports_list`)
5. **No new libraries needed** — uses existing Tailwind, lucide-react icons, safeFetch abstraction
6. **Graceful degradation** — all new sections handle null/empty data without crashing the page
7. **Accessibility** — copy buttons are keyboard-navigable with aria-labels and visible focus rings
8. **Deterministic** — no LLM inference, all stack detection is rule-based classification
9. **Isolated** — no changes to graph engine, websocket systems, ingestion architecture, other pages, routing, or global styles. Implementation is additive and easy to revert.
