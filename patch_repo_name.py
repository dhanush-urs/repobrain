import re

with open("apps/web/app/repos/[repoId]/page.tsx", "r") as f:
    content = f.read()

old_name_logic = 'const repoName = repo.repo_url?.split("/").pop() || "Unknown Repository";'
new_name_logic = 'const repoName = repo.repo_url?.split("/").pop()?.replace(".git", "") || "Unknown Repository";'

content = content.replace(old_name_logic, new_name_logic)

with open("apps/web/app/repos/[repoId]/page.tsx", "w") as f:
    f.write(content)

print("Patched repo name in page.tsx")
