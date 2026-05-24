import re

content = open("apps/api/app/workers/tasks_ingest.py").read()

content = content.replace("from app.services.overview_insights_service import clear_overview_cache", "from app.services.overview_insights_service import _OVERVIEW_CACHE, _OVERVIEW_CACHE_TIMESTAMPS")
content = content.replace("clear_overview_cache(repository_id)", "_OVERVIEW_CACHE.pop(repository_id, None)\n                _OVERVIEW_CACHE_TIMESTAMPS.pop(repository_id, None)")

open("apps/api/app/workers/tasks_ingest.py", "w").write(content)
