with open("apps/api/app/api/v1/health.py", "r") as f:
    content = f.read()

content = content.replace('@router.get("/system/health/contracts")', '@router.get("/contracts")')

with open("apps/api/app/api/v1/health.py", "w") as f:
    f.write(content)
