import re

with open('apps/api/app/services/repo_classifier_v2.py', 'r') as f:
    content = f.read()

replacement = """            elif p_lower.endswith("package.json"):
                import json
                try:
                    data = json.loads(content)
                    for dep_dict in [data.get("dependencies", {}), data.get("devDependencies", {})]:
                        manifest_packages.update(k.lower() for k in dep_dict)
                except Exception:
                    pass
            elif p_lower.endswith("cargo.toml"):
                for line in content.splitlines():
                    line = line.strip()
                    if line.startswith("[") or "=" not in line: continue
                    pkg = line.split("=")[0].strip().strip('"\'').lower()
                    if pkg and not pkg.startswith("#"): manifest_packages.add(pkg)"""

content = re.sub(r'            elif p_lower\.endswith\("package\.json"\):.*?pass', replacement, content, flags=re.DOTALL)

with open('apps/api/app/services/repo_classifier_v2.py', 'w') as f:
    f.write(content)
