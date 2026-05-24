import re

with open("apps/api/app/parsers/framework_detector.py", "r") as f:
    content = f.read()

new_kernel_logic = """    res = sorted(list(detected))
    
    # --- LINUX KERNEL / SYSTEM SOFTWARE OVERRIDE ---
    kernel_indicators = {"Kconfig", "vmlinux", "Makefile"}
    kernel_dirs = {"arch", "mm", "fs", "kernel", "ipc"}
    
    # Basic check for kernel structure
    has_kernel_files = sum(1 for p in all_files if p.name in kernel_indicators) >= 2
    has_kernel_dirs = False
    if repo_root.exists():
        for kd in kernel_dirs:
            if (repo_root / kd).is_dir():
                has_kernel_dirs = True
                break

    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go", ".S", ".asm"}
    sys_file_count = sum(1 for p in all_files if p.suffix.lower() in system_code_exts)
    web_file_count = sum(1 for p in all_files if p.suffix.lower() in {".html", ".css", ".js", ".ts"})
    
    is_system_heavy = sys_file_count > web_file_count and sys_file_count > 0

    if (has_kernel_files and has_kernel_dirs) or (is_system_heavy and sys_file_count > 500):
        # Force classification to System Software, override all frontend noise
        res = ["Kernel / System Software"]
        return res, {
            "candidate": "Kernel / System Software",
            "confidence": 1.0,
            "evidence_sources": ["System Directories", "System Code Dominance"],
            "locked": True
        }

    new_state = {}"""

old_kernel_logic = """    res = sorted(list(detected))
    
    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go"}
    sys_file_count = sum(1 for p in all_files if p.suffix.lower() in system_code_exts)
    web_file_count = sum(1 for p in all_files if p.suffix.lower() in {".html", ".css", ".js"})
    
    is_system_heavy = sys_file_count > web_file_count and sys_file_count > 0

    new_state = {}"""

if old_kernel_logic in content:
    content = content.replace(old_kernel_logic, new_kernel_logic)
    with open("apps/api/app/parsers/framework_detector.py", "w") as f:
        f.write(content)
    print("Updated framework_detector.py")
else:
    print("Could not find the target block in framework_detector.py")
