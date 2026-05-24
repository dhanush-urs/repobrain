import re

with open("apps/api/app/services/indexing_healer.py", "r") as f:
    content = f.read()

old_code = """        now = datetime.now(timezone.utc)
        cutoff = now.timestamp() - WATCHDOG_STALE_SECONDS

        stuck_repos = list(db.scalars(
            select(Repository).where(
                Repository.status.in_(list(_RUNNING_STATUSES)),
                Repository.updated_at < datetime.fromtimestamp(cutoff, tz=timezone.utc),
            )
        ).all())"""

new_code = """        now = datetime.now(timezone.utc)
        min_cutoff = now.timestamp() - 300

        potential_stuck_repos = list(db.scalars(
            select(Repository).where(
                Repository.status.in_(list(_RUNNING_STATUSES)),
                Repository.updated_at < datetime.fromtimestamp(min_cutoff, tz=timezone.utc),
            )
        ).all())

        stuck_repos = []
        for repo in potential_stuck_repos:
            estimated_timeout = max(300, min(1800, (repo.total_files or 0) * 0.05))
            if repo.updated_at.timestamp() < now.timestamp() - estimated_timeout:
                stuck_repos.append(repo)"""

if old_code in content:
    content = content.replace(old_code, new_code)
    with open("apps/api/app/services/indexing_healer.py", "w") as f:
        f.write(content)
    print("Updated indexing_healer.py successfully")
else:
    print("Failed to find old code block in indexing_healer.py")
