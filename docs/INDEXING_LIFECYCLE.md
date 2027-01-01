# Indexing Lifecycle & Cache Invalidation

This document explains the architecture of the repository indexing → overview
transition in RepoBrain. Read this before modifying `IndexingPoller.tsx`,
`page.tsx`, or any code that touches repo status polling or navigation.

---

## Overview

When a user adds a repository, the backend runs a multi-stage indexing pipeline:

```
pending → indexing → parsing → embedding → ready
                                         ↘ failed
```

The frontend must detect when the pipeline completes and automatically render
the overview page — without requiring a manual refresh.

---

## The Problem: Next.js App Router Caching

The overview page (`/repos/[repoId]`) is a **React Server Component** (RSC).
Server Components run on the server and produce an RSC payload that Next.js
caches in multiple layers:

1. **Prefetch cache** — when the user is on the repos list, Next.js prefetches
   `/repos/[repoId]` in the background. This captures the RSC payload while
   the repo is still `"indexing"`.

2. **Navigation cache** — when `router.push()` or `router.refresh()` is called,
   Next.js may serve the cached RSC payload instead of making a fresh server
   request.

3. **HTTP cache** — intermediary proxies, CDNs, or the browser itself may cache
   the `/api/v1/repos/{id}` status response.

All three layers can cause the page to show a stale `"indexing"` state even
after the backend has set the status to `"ready"`.

---

## The Solution

### 1. `prefetch={false}` on repo list links

```tsx
// apps/web/app/repos/page.tsx
<Link href={`/repos/${repo.id}`} prefetch={false}>
```

**WHY**: Without `prefetch={false}`, Next.js prefetches the overview page while
the user is on the repos list. This captures an RSC payload with
`status="indexing"`. When the user later navigates to the overview, Next.js
serves this stale payload instead of making a fresh server request.

**DO NOT** remove `prefetch={false}` or change it to `prefetch={true}`.

---

### 2. `window.location.href` instead of `router.refresh()`

```tsx
// apps/web/components/repo/IndexingPoller.tsx
window.location.href = `/repos/${repoId}`;
```

**WHY**: `router.refresh()` was tried first and found to be insufficient.
It calls `router.refresh()` which is supposed to re-run the Server Component,
but Next.js App Router can silently serve a cached RSC payload from the
navigation cache instead of making a fresh server request. This means the page
re-renders with the old `status="indexing"` data.

`window.location.href` is a **hard navigation** — it bypasses the entire
Next.js navigation cache and forces a full browser navigation with a fresh
server round-trip. The Server Component always runs with fresh data.

**DO NOT** replace `window.location.href` with `router.refresh()`,
`router.push()`, or any other Next.js navigation primitive. They are all
subject to the navigation cache.

---

### 3. Cache-busting query param on poll fetches

```tsx
// apps/web/components/repo/IndexingPoller.tsx
const res = await fetch(`/api/v1/repos/${repoId}?t=${Date.now()}`, {
  cache: "no-store",
  headers: { "Cache-Control": "no-cache, no-store, must-revalidate" },
});
```

**WHY**: The `?t=<timestamp>` parameter makes every poll request unique. This
prevents any intermediary HTTP cache (CDN, reverse proxy, browser cache) from
serving a stale status response. Without it, a cached `status="indexing"`
response could be served even after the backend has committed `status="ready"`.

**DO NOT** remove the `?t=${Date.now()}` parameter or the `Cache-Control`
headers from poll fetches.

---

### 4. `export const revalidate = 0` on the overview page

```tsx
// apps/web/app/repos/[repoId]/page.tsx
export const dynamic = "force-dynamic";
export const revalidate = 0;
```

**WHY**: These directives tell Next.js to never cache the overview page at the
framework level. Without them, Next.js may cache the Server Component output
and serve it for subsequent requests.

**DO NOT** remove these exports or change `revalidate` to a positive number.

---

## Polling Model

`IndexingPoller` is a `"use client"` component that:

1. Mounts inside the `readiness === "in_progress"` branch of `page.tsx`
2. Polls `/api/v1/repos/{repoId}?t={timestamp}` every 3 seconds
3. Classifies the status as `IN_PROGRESS` or `TERMINAL`
4. On `TERMINAL` status: fires `window.location.href = /repos/${repoId}`
5. On timeout (5 minutes): shows a recovery UI with "Keep waiting" and "View logs"

### Terminal statuses

```
ready   → navigate to overview
failed  → navigate to overview (shows RepoRecoveryPanel)
error   → navigate to overview (shows RepoRecoveryPanel)
```

### In-progress statuses (keep polling)

```
indexing, parsing, cloning, connected, embedding,
indexed, parsed, parsed_with_errors, embedded_with_errors
```

Note: `"indexed"` is in-progress, not terminal. It means files were ingested
but embedding is still running. The pipeline always sets `"ready"` as the
final terminal state when files > 0.

---

## Backend Pipeline

The Celery worker (`tasks_ingest.py`) runs the pipeline:

```
CLONE → CLASSIFY → INGEST → PARSE → EMBED → FINALIZE
```

The finalization stage:
1. Sets `repository.status = "ready"` (always, when files > 0)
2. Sets `job.status = "completed"`
3. Commits to the database
4. Logs: `FINAL STATUS AFTER COMMIT: status=ready`

The API endpoint (`GET /api/v1/repos/{id}`) logs every status poll:
```
[get_repo] repo_id=... status=ready
```

Use these logs to trace the pipeline → DB → API → poller chain.

---

## Regression Tests

The E2E test `apps/web/e2e/indexing-lifecycle.spec.ts` imports a small public repository in an isolated CI database, waits for its browser-rendered live Status summary to reach `ready`, confirms the backend reports indexed files, and verifies readiness persists after a reload. The current overview uses client-side polling in `OverviewContent`, not the historic hard-navigation implementation described above. Additional failed-repository, navigation-away, and cross-repository scenarios still need dedicated regression coverage.

Run before merging any changes to:
- `IndexingPoller.tsx`
- `page.tsx` (overview)
- `repoReadiness.ts`
- `tasks_ingest.py`
- `repos.py` (API)

```bash
pnpm --filter repobrain-web run test:e2e:lifecycle
```

---

## Common Mistakes to Avoid

| Mistake | Why it breaks things |
|---|---|
| Removing `prefetch={false}` from repo list links | Next.js prefetches stale `"indexing"` RSC payload |
| Replacing `window.location.href` with `router.refresh()` | Navigation cache serves stale RSC payload |
| Removing `?t=${Date.now()}` from poll fetches | HTTP cache serves stale status response |
| Adding `"indexed"` to `TERMINAL_STATUSES` in the poller | Navigates before embedding completes |
| Removing `export const revalidate = 0` from page.tsx | Next.js caches the Server Component output |
| Moving `IndexingPoller` outside the `in_progress` branch | Poller mounts on every page load, not just during indexing |
