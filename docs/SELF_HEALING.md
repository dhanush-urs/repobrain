# RepoBrain Self-Healing Indexing System

## Overview

RepoBrain's indexing pipeline automatically recovers from failures without user intervention. The system classifies failures, retries recoverable errors with exponential backoff, and preserves partial success whenever possible.

## Architecture

### Components

1. **IndexingHealer** (`app/services/indexing_healer.py`)
   - Failure classification engine
   - Retry orchestration
   - Partial success detection
   - Stage-level recovery

2. **Watchdog** (`app/workers/tasks_watchdog.py`)
   - Periodic scan (every 60s via Celery beat)
   - Detects stuck repos (no update >120s)
   - Triggers auto-heal

3. **Hardened Pipeline** (`app/workers/tasks_ingest.py`)
   - Every stage wrapped in try/except
   - Never crashes the worker
   - Calls healer on all failures

### Database Schema

**New columns in `repositories`:**
- `failure_type` — auth | not_found | timeout | parser_error | embedding_error | storage_error | unknown
- `last_error` — full error message (truncated to 2000 chars)
- `retry_count` — number of auto-retry attempts (max 3)

**New columns in `repo_jobs`:**
- `failure_type` — same as above
- `failed_stage` — clone | classify | ingest | parse | embed
- `retry_count` — inherited from repository
- `last_error` — full error message

## Failure Classification

### Terminal Failures (no auto-retry)

| Type | Trigger Keywords | User Action Required |
|------|-----------------|---------------------|
| `auth` | authentication required, 401, 403, permission denied | Set `GITHUB_TOKEN` in `.env` |
| `not_found` | repository not found, 404, does not exist | Fix repo URL or set token for private repos |

### Recoverable Failures (auto-retry with backoff)

| Type | Trigger Keywords | Max Retries |
|------|-----------------|-------------|
| `timeout` | timeout, connection reset, network | 3 |
| `parser_error` | syntaxerror, parseerror, ast | 3 |
| `embedding_error` | embedding, sentence-transformers | 3 |
| `storage_error` | permission denied: '/data', no space left | 3 |
| `unknown` | any other exception | 3 |

## Retry Strategy

### Exponential Backoff

- Retry 1: 10 seconds
- Retry 2: 30 seconds
- Retry 3: 90 seconds

After 3 retries, the repo is marked `failed` with `failure_type` preserved.

### Stage-Level Recovery

The healer inspects the repository's current state and resumes from the earliest incomplete stage:

| Current State | Resume From |
|--------------|-------------|
| Files in DB, no chunks | `embed` (skip clone, ingest, parse) |
| Files in DB, chunks exist | Already done (no-op) |
| Local `.git` exists, no files | `ingest` (skip clone) |
| No local path | `clone` (full pipeline) |

This prevents wasting time re-cloning or re-parsing when only embedding failed.

## Partial Success

If **any files** were ingested before a failure, the repo is marked as **partial success** rather than failed:

- **Status:** `ready` (if chunks exist) or `indexed` (if no chunks)
- **Job status:** `completed`
- **Message:** "Partial success: N files indexed, M chunks. Error during indexing: ..."

This ensures that even if embedding fails, the file inventory and graph data remain accessible.

## Watchdog

### Detection

Every 60 seconds, the watchdog scans for repos in running states (`pending`, `indexing`, `parsing`, `embedding`) whose `updated_at` is older than 120 seconds.

### Recovery

For each stuck repo:
1. Determine the stage it was stuck at (based on status)
2. Call `IndexingHealer.handle_stuck(repo)`
3. Healer treats it as a timeout failure
4. Retry is scheduled with backoff

### Logs

```
[Watchdog] Found 2 stuck repo(s)
[Healer/Watchdog] repo=abc123 status=indexing appears stuck — triggering recovery
[Healer] Scheduled retry task=xyz789 for repo=abc123 in 10s
```

## API Response

The `/api/v1/repos/{id}` endpoint now includes self-healing metadata:

```json
{
  "id": "abc123",
  "status": "failed",
  "failure_type": "auth",
  "last_error": "Authentication required — the repository at https://github.com/...",
  "retry_count": 0
}
```

### Status Values

| Status | Meaning |
|--------|---------|
| `pending` | Queued, not started |
| `indexing` | Clone/ingest in progress |
| `parsing` | Symbol extraction in progress |
| `embedding` | Vector generation in progress |
| `retrying` | Auto-retry scheduled (check `retry_count`) |
| `ready` | Fully indexed with chunks |
| `indexed` | Files ingested, no chunks (partial) |
| `failed` | Terminal failure (check `failure_type`) |

## Testing

### Manual Tests

1. **Auth failure (terminal):**
   ```bash
   curl -X POST http://localhost:8000/api/v1/repos \
     -H "Content-Type: application/json" \
     -d '{"repo_url": "https://github.com/private/repo.git", "name": "test-auth"}'
   
   # Expected: status=failed, failure_type=auth, retry_count=0
   ```

2. **Not found (terminal):**
   ```bash
   curl -X POST http://localhost:8000/api/v1/repos \
     -H "Content-Type: application/json" \
     -d '{"repo_url": "https://github.com/nonexistent/repo.git", "name": "test-404"}'
   
   # Expected: status=failed, failure_type=not_found, retry_count=0
   ```

3. **Watchdog (stuck repo):**
   ```sql
   -- Manually create a stuck repo
   INSERT INTO repositories (id, name, full_name, repo_url, provider, is_private, status, updated_at, created_at, total_files, total_symbols, retry_count)
   VALUES (
     'test-stuck-001',
     'stuck-test',
     'test/stuck-test',
     'https://github.com/test/stuck.git',
     'github',
     false,
     'indexing',
     NOW() - INTERVAL '5 minutes',
     NOW(),
     0, 0, 0
   );
   
   -- Trigger watchdog manually
   docker exec repobrain-worker celery -A app.workers.celery_app call app.workers.tasks_watchdog.watchdog_scan
   
   # Expected: watchdog detects stuck repo, schedules retry
   ```

### Contract Tests

All 32 contracts pass with self-healing enabled:

```bash
python3 repobrain/scripts/test_repobrain_hybrid.py --contracts --indexed-only
# Expected: 32/32 passing
```

## Monitoring

### Worker Logs

Key log patterns to monitor:

```
[Healer] repo=<id> stage=<stage> failure_type=<type> retry=<n>/3
[Healer] Scheduled retry task=<task_id> for repo=<id> in <delay>s
[Healer] repo=<id> partial success: <files> files, <chunks> chunks
[Watchdog] Found <n> stuck repo(s)
[Watchdog] Scan complete: <healed> healed, <errors> errors
```

### Database Queries

**Find all failed repos with retry exhaustion:**
```sql
SELECT id, name, status, failure_type, retry_count, last_error
FROM repositories
WHERE status = 'failed' AND retry_count >= 3;
```

**Find repos currently retrying:**
```sql
SELECT id, name, status, failure_type, retry_count, updated_at
FROM repositories
WHERE status = 'retrying'
ORDER BY updated_at DESC;
```

**Job failure breakdown:**
```sql
SELECT failure_type, failed_stage, COUNT(*) as count
FROM repo_jobs
WHERE status = 'failed'
GROUP BY failure_type, failed_stage
ORDER BY count DESC;
```

## Configuration

### Environment Variables

- `GITHUB_TOKEN` — Required for private repos (prevents auth failures)
- `REPO_STORAGE_ROOT` — Must be writable (default: `/app/data/repos`)

### Celery Beat Schedule

The watchdog runs every 60 seconds. To adjust:

```python
# app/workers/celery_app.py
beat_schedule={
    "watchdog-scan-every-60s": {
        "task": "app.workers.tasks_watchdog.watchdog_scan",
        "schedule": 60.0,  # Change this value
    },
}
```

### Retry Limits

To change max retries or backoff delays:

```python
# app/services/indexing_healer.py
MAX_RETRIES = 3  # Change this

def _backoff_delay(self, retry_count: int) -> int:
    delays = [10, 30, 90]  # Change these (seconds)
    return delays[min(retry_count, len(delays) - 1)]
```

## Troubleshooting

### Repo stuck in "retrying" forever

**Cause:** Worker crashed before retry task was dispatched.

**Fix:**
```sql
UPDATE repositories SET status = 'failed' WHERE status = 'retrying' AND updated_at < NOW() - INTERVAL '10 minutes';
```

### Watchdog not running

**Check:** Celery beat is running:
```bash
docker logs repobrain-worker | grep "beat_schedule"
```

**Fix:** Ensure worker is started with beat enabled (already configured in docker-compose).

### All repos failing with "storage_error"

**Cause:** `/app/data/repos` not writable inside container.

**Fix:**
```bash
# On host
chmod -R 777 repobrain/data/repos
docker compose -f repobrain/infra/compose/docker-compose.dev.yml restart worker
```

## Future Enhancements

1. **Adaptive backoff** — increase delay based on failure type
2. **Circuit breaker** — pause retries if >50% of repos are failing
3. **Notification hooks** — webhook/email on terminal failures
4. **Retry budget** — global limit on concurrent retries to prevent thundering herd
5. **Stage checkpointing** — persist stage completion to DB for crash recovery
