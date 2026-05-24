import re

with open("apps/web/components/repo/OverviewContent.tsx", "r") as f:
    content = f.read()

content = content.replace(
    '<RepoRecoveryPanel repoId={repoId} repoStatus={repo.status} autoHeal={true} />',
    '<RepoRecoveryPanel repoId={repoId} repoStatus={repo.status} isPartial={repo.indexing_mode === "partial"} autoHeal={true} />'
)

with open("apps/web/components/repo/OverviewContent.tsx", "w") as f:
    f.write(content)

print("Patched OverviewContent.tsx")
