import re

with open("apps/api/app/db/models/repository.py", "r") as f:
    content = f.read()

# Add JSON import
if "from sqlalchemy import" in content and " JSON" not in content:
    content = content.replace("from sqlalchemy import ", "from sqlalchemy import JSON, ")

# Add the new fields
search_marker = "    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)"

replacement = """    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lifetime_retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    watchdog_heal_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Telemetry and Execution modes
    indexing_mode: Mapped[str | None] = mapped_column(String(50), nullable=True)
    analysis_metrics: Mapped[dict | None] = mapped_column(JSON, nullable=True)"""

content = content.replace(search_marker, replacement)

with open("apps/api/app/db/models/repository.py", "w") as f:
    f.write(content)

print("repository.py patched")
