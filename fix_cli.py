import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

replacement = """        metadata = {
            "has_modules": False,
            "is_monorepo": False,
            "deployable_units": 0,
            "rpc_boundaries": False,
            "monolith_entrypoint": False,
            "is_server_runtime": False,
            "is_language_runtime": False,
            "is_tool": False,
            "is_cli": False,
            "has_lib_exports": False,
            "languages": list(set(f[1] for f in files if f[1]))
        }
        
        for path, lang, file_kind, content, _, _, _, _, _ in files:
            p_lower = (path or "").lower()
            if not content: continue
            
            # Detect Language Runtime (C/C++ core with parsing/evaluating)
            if lang in ("C", "C++") and ("eval" in p_lower or "parse" in p_lower or "compiler" in p_lower):
                metadata["is_language_runtime"] = True
                
            # Detect Server (ASGI/WSGI protocol implementations without necessarily being an app)
            if "asgi" in content.lower() and "protocol" in p_lower:
                metadata["is_server_runtime"] = True
                
            # Detect Tool (Rust/Go CLI tools)
            if p_lower.endswith("cargo.toml") and "bin]" in content.lower():
                metadata["is_tool"] = True
                
            if p_lower.endswith("setup.py") or p_lower.endswith("pyproject.toml"):
                if "scripts=" in content.lower() or "[project.scripts]" in content.lower() or "console_scripts" in content.lower():
                    metadata["is_cli"] = True
                metadata["has_lib_exports"] = True"""

content = re.sub(r'        metadata = \{\n            "has_modules": False,.*?metadata\["has_lib_exports"\] = True', replacement, content, flags=re.DOTALL)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
