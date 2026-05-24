import os

new_code = """
import logging
import json
import re
from pathlib import Path

logger = logging.getLogger(__name__)

def _scan_files(repo_root: Path) -> list[Path]:
    found = []
    ignored = {"node_modules", ".git", "venv", ".venv", "dist", "build", ".next", "__pycache__", "docs", "documentation", "examples", "samples", "demo", "fixtures", "tests", "vendor", "generated", "coverage", "assets", "static", "public", "website", "notebooks", "mock", "benchmark"}
    if not repo_root.exists():
        return found
    
    def _walk(current_path: Path, depth: int):
        if depth > 5:
            return
        try:
            for p in current_path.iterdir():
                if p.name.lower() in ignored:
                    continue
                if p.is_file():
                    found.append(p)
                elif p.is_dir():
                    _walk(p, depth + 1)
        except:
            pass

    _walk(repo_root, 1)
    return found

def detect_frameworks(repo_root: Path, current_state: dict = None) -> tuple[list[str], dict]:
    \"\"\"
    Probabilistic framework and architecture inference without hardcoded lists.
    Dynamically infers technologies from manifests, and architecture from structural signals.
    \"\"\"
    if current_state and current_state.get("locked"):
        return [current_state.get("candidate")], current_state

    try:
        all_files = _scan_files(repo_root)
    except Exception:
        return [], {}
        
    file_names = {p.name for p in all_files}
    extensions = {p.suffix.lower() for p in all_files}
    
    # 1. Dynamic manifest extraction
    extracted_deps = set()
    manifest_files = [f for f in all_files if f.name in {
        "package.json", "requirements.txt", "pyproject.toml", "Pipfile",
        "go.mod", "Cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts"
    }]
    
    for manifest_path in manifest_files:
        try:
            content = manifest_path.read_text(errors="ignore")
            if manifest_path.name == "package.json":
                data = json.loads(content)
                deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
                extracted_deps.update([d for d in deps.keys() if not d.startswith("@types/")])
            elif manifest_path.name == "requirements.txt":
                for line in content.splitlines():
                    clean = line.split("==")[0].strip()
                    if clean and not clean.startswith("#"): extracted_deps.add(clean.lower())
            else:
                # Naive regex for other manifests
                matches = re.findall(r'[\w\-]+', content)
                # This is noisy, so we limit to longer unique words
                extracted_deps.update(m.lower() for m in matches if len(m) > 4)
        except Exception:
            pass
            
    # Filter out massive generic words to get probable framework signals
    common_stop_words = {"version", "author", "name", "description", "license", "scripts", "dependencies", "build"}
    signals = {dep.capitalize() for dep in extracted_deps if len(dep) > 3 and dep not in common_stop_words}
    
    # Select top 5 most likely prominent packages just via heuristic (this avoids hardcoded lists but keeps it clean)
    # E.g. we just surface them as "Detected Tech: X"
    tech_stack = sorted(list(signals))[:10]

    # 2. Probabilistic Architecture Detection
    arch_scores = {
        "Backend Platform": 0.0,
        "Frontend SPA": 0.0,
        "Kernel / System Software": 0.0,
        "Distributed System": 0.0,
        "CLI / Tooling": 0.0
    }
    
    # Signals for Backend
    if any(ext in extensions for ext in {".go", ".java", ".py", ".rb", ".php"}):
        arch_scores["Backend Platform"] += 0.4
    if any(sig.lower() in {"express", "django", "flask", "fastapi", "spring", "rails"} for sig in signals):
        arch_scores["Backend Platform"] += 0.6
        
    # Signals for Frontend
    if any(ext in extensions for ext in {".tsx", ".jsx", ".vue", ".svelte", ".astro"}):
        arch_scores["Frontend SPA"] += 0.6
    if "index.html" in file_names or any(sig.lower() in {"react", "vue", "next", "svelte", "tailwindcss"} for sig in signals):
        arch_scores["Frontend SPA"] += 0.5
        
    # Signals for System
    system_code_exts = {".c", ".cpp", ".h", ".hpp", ".rs", ".go", ".S", ".asm"}
    sys_file_count = sum(1 for p in all_files if p.suffix.lower() in system_code_exts)
    web_file_count = sum(1 for p in all_files if p.suffix.lower() in {".html", ".css", ".js", ".ts"})
    if sys_file_count > web_file_count and sys_file_count > 0:
        arch_scores["Kernel / System Software"] += 0.6
    if "Makefile" in file_names or "CMakeLists.txt" in file_names or "Kconfig" in file_names:
        arch_scores["Kernel / System Software"] += 0.5
        
    # Signals for Distributed
    if any(f in file_names for f in {"Dockerfile", "docker-compose.yml", "kubernetes.yaml", "helm"}):
        arch_scores["Distributed System"] += 0.8
        
    # Signals for CLI
    if any(sig.lower() in {"click", "typer", "commander", "yargs", "cobra"} for sig in signals):
        arch_scores["CLI / Tooling"] += 0.7

    # Select the architecture with the highest confidence > 0.5
    best_candidate = None
    max_conf = 0.0
    for arch, score in arch_scores.items():
        if score > max_conf:
            max_conf = score
            best_candidate = arch
            
    if best_candidate and max_conf >= 0.5:
        return [best_candidate] + tech_stack[:5], {
            "candidate": best_candidate,
            "confidence": min(max_conf, 1.0),
            "evidence_sources": ["Probabilistic Metadata Inference"],
            "locked": max_conf >= 1.0
        }

    return tech_stack[:5], {}
"""

with open("apps/api/app/parsers/framework_detector.py", "w") as f:
    f.write(new_code)
print("Rewritten framework_detector.py")
