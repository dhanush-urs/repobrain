from enum import Enum

class SourceRole(str, Enum):
    PRODUCTION_SOURCE = "PRODUCTION_SOURCE"
    TEST = "TEST"
    EXAMPLE = "EXAMPLE"
    FIXTURE = "FIXTURE"
    DOCUMENTATION = "DOCUMENTATION"
    CONFIGURATION = "CONFIGURATION"
    BUILD = "BUILD"
    CI = "CI"
    RUNTIME_ENTRYPOINT = "RUNTIME_ENTRYPOINT"
    GENERATED = "GENERATED"
    VENDOR = "VENDOR"
    UNKNOWN = "UNKNOWN"

def determine_source_role(path: str, is_generated: bool = False, is_vendor: bool = False) -> SourceRole:
    if is_generated: return SourceRole.GENERATED
    if is_vendor: return SourceRole.VENDOR
    
    p = (path or "").lower()
    
    if any(p.startswith(prefix) for prefix in [".github/", ".gitlab/", ".circleci/"]) or "jenkinsfile" in p:
        return SourceRole.CI
        
    if "test" in p or "spec" in p:
        if "fixture" in p or "mock" in p or "stub" in p:
            return SourceRole.FIXTURE
        return SourceRole.TEST
        
    if "/src/main/" in p or p.startswith("src/main/"):
        pass
    elif any(seg in p.split("/") for seg in ("examples", "example", "samples", "sample", "demo", "demos")):
        return SourceRole.EXAMPLE
        
    if p.endswith((".md", ".rst", ".txt")) or "doc" in p or "readme" in p:
        return SourceRole.DOCUMENTATION
        
    if p.endswith(("package.json", "go.mod", "cargo.toml", "pom.xml", "build.gradle", "requirements.txt", "pyproject.toml", "setup.py", "webpack.config.js", "vite.config.ts")):
        return SourceRole.BUILD
        
    if p.endswith((".toml", ".json", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".config", ".properties", ".env")):
        return SourceRole.CONFIGURATION
        
    entrypoints = {"main.py", "app.py", "index.js", "index.ts", "main.go", "cmd/main.go", "manage.py", "program.cs", "program.java", "main.rs", "src/main.rs", "bin/main.rs", "wsgi.py", "asgi.py", "server.js", "server.ts", "page.tsx", "page.jsx"}
    if any(p.endswith(e) for e in entrypoints):
        return SourceRole.RUNTIME_ENTRYPOINT
        
    return SourceRole.PRODUCTION_SOURCE
