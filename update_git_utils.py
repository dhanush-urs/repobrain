import re

with open("apps/api/app/utils/git_utils.py", "r") as f:
    content = f.read()

# Add --single-branch to clone options
content = content.replace(
    'multi_options=["--template=", "--filter=blob:none", "--depth=1"]',
    'multi_options=["--template=", "--filter=blob:none", "--depth=1", "--single-branch"]'
)

with open("apps/api/app/utils/git_utils.py", "w") as f:
    f.write(content)
print("Updated git_utils.py")
