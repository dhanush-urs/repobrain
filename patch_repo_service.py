import re

with open("apps/api/app/services/repository_service.py", "r") as f:
    content = f.read()

# Add indexing_mode to RepoResponse
content = content.replace(
    "                status=existing.status,",
    "                status=existing.status,\n                indexing_mode=existing.indexing_mode,"
)

content = content.replace(
    "                    status=db_repo.status,",
    "                    status=db_repo.status,\n                    indexing_mode=db_repo.indexing_mode,"
)

content = content.replace(
    '            "status": "connected",',
    '            "status": "connected",\n            "indexing_mode": None,'
)

with open("apps/api/app/services/repository_service.py", "w") as f:
    f.write(content)

print("Patched repository_service.py")
