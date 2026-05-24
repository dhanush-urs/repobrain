import re

with open("apps/api/app/schemas/repository.py", "r") as f:
    content = f.read()

# Add indexing_mode
if "indexing_mode: str | None = None" not in content:
    content = content.replace(
        "    retry_count: int = 0",
        "    retry_count: int = 0\n    indexing_mode: str | None = None"
    )

with open("apps/api/app/schemas/repository.py", "w") as f:
    f.write(content)

with open("apps/web/lib/types.ts", "r") as f:
    ts_content = f.read()

if "indexing_mode?: string | null;" not in ts_content:
    ts_content = ts_content.replace(
        "  retry_count?: number;",
        "  retry_count?: number;\n  indexing_mode?: string | null;"
    )

with open("apps/web/lib/types.ts", "w") as f:
    f.write(ts_content)

print("Added indexing_mode to schema and types")
