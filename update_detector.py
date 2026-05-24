content = open("apps/api/app/parsers/framework_detector.py").read()

# 1. Update _scan_files ignored list
old_ignored = 'ignored = {"node_modules", ".git", "venv", ".venv", "dist", "build", ".next", "__pycache__"}'
new_ignored = 'ignored = {"node_modules", ".git", "venv", ".venv", "dist", "build", ".next", "__pycache__", "docs", "documentation", "examples", "samples", "demo", "fixtures", "tests", "vendor", "generated", "coverage", "assets", "static", "public", "website", "notebooks", "mock", "benchmark"}'

content = content.replace(old_ignored, new_ignored)

# 2. Fix sys_file_count logic
old_sys = """    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go"}
    sys_file_count = sum(1 for ext in extensions if ext in system_code_exts)
    web_file_count = sum(1 for ext in extensions if ext in {".html", ".css", ".js"})"""

new_sys = """    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go"}
    sys_file_count = sum(1 for p in all_files if p.suffix.lower() in system_code_exts)
    web_file_count = sum(1 for p in all_files if p.suffix.lower() in {".html", ".css", ".js"})"""

content = content.replace(old_sys, new_sys)

open("apps/api/app/parsers/framework_detector.py", "w").write(content)
