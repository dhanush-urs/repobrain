import re
from pathlib import PurePosixPath
from sqlalchemy.orm import Session
from sqlalchemy import select
from collections import defaultdict

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge

from app.repo_intelligence.evidence import Evidence, EvidenceKind, Confidence, ClassificationResult
from app.repo_intelligence.entities import EntityType
from app.repo_intelligence.source_roles import determine_source_role, SourceRole
from app.repo_intelligence.classifier import IntelligenceClassifier

# Hardcoded known entities for typing
FRAMEWORKS = {
    "click", "typer", "commander", "cobra", "clap",
    "fastapi", "flask", "django", "express", "spring",
    "react", "vue", "next", "nuxt", "svelte",
    "tensorflow", "pytorch", "celery", "kubernetes",
    "tailwindcss", "tailwind",
    "postgres", "postgresql", "docker", "redis", "mongodb",
    "sqlalchemy", "pydantic",
}
TESTING = {"pytest", "jest", "unittest", "mocha", "junit", "testify", "vitest", "cypress"}
_TESTING_IMPORT_PATTERNS: dict[str, re.Pattern] = {
    "pytest": re.compile(r"^\s*(?:import\s+pytest\b|from\s+pytest\b)", re.MULTILINE),
    "unittest": re.compile(r"^\s*(?:import\s+unittest\b|from\s+unittest\b)", re.MULTILINE),
    "jest": re.compile(r"(?:from\s+['\"]@?jest(?:/[^'\"]*)?['\"]|require\(\s*['\"]@?jest(?:/[^'\"]*)?['\"]\s*\)|\bjest\.(?:mock|fn|spyOn|describe|useFakeTimers)\b)"),
    "mocha": re.compile(r"(?:from\s+['\"]mocha['\"]|require\(\s*['\"]mocha['\"]\s*\))"),
    "junit": re.compile(r"(?:^\s*import\s+(?:static\s+)?org\.junit\.|<artifactId>\s*junit(?:-jupiter)?\s*</artifactId>)", re.MULTILINE),
    "testify": re.compile(r"github\.com/stretchr/testify"),
    "vitest": re.compile(r"(?:from\s+['\"]vitest['\"]|require\(\s*['\"]vitest['\"]\s*\))"),
    "cypress": re.compile(r"(?:from\s+['\"]cypress['\"]|require\(\s*['\"]cypress['\"]\s*\)|\bcy\.visit\()"),
}
STD_LIB_PYTHON = {"os", "sys", "json", "datetime", "typing", "pathlib", "re", "collections", "threading", "asyncio"}

class NewRepoClassifier:
    def __init__(self, db: Session):
        self.db = db
        
    def classify(self, repository_id: str) -> dict:
        files = self.db.execute(
            select(File.path, File.language, File.file_kind, File.content, File.line_count,
                   File.is_generated, File.is_vendor, File.imports_list, File.framework_hints)
            .where(File.repository_id == repository_id)
        ).all()
        
        if not files:
            return self._empty_result()
            
        _SKIP_MANIFEST_DIRS = frozenset({
            "example", "examples", "doc", "docs", "docs_src",
            "test", "tests", "__tests__", "fixture", "fixtures",
            "testdata", "bench", "benchmarks", "demo", "demos",
            "node_modules", "vendor",
        })
        _TEST_ONLY_HINTS = frozenset({
            "pytest", "unittest", "mocha", "jest", "vitest", "cypress",
            "playwright", "supertest", "junit", "testng", "mockito",
            "assertj", "testify", "ginkgo", "gomock",
        })
        manifest_packages = set()
        for path, _, _, content, _, _, _, imports_list, framework_hints in files:
            norm_parts = (path or "").replace("\\", "/").lower().split("/")[:-1]
            in_non_prod_dir = bool(set(norm_parts) & _SKIP_MANIFEST_DIRS)
            p_lower = (path or "").lower()
            is_req_test_file = p_lower.endswith(("requirements/tests.txt", "requirements/tests.in", "requirements-dev.txt"))

            if framework_hints and not in_non_prod_dir:
                for h in framework_hints.split(","):
                    if h.strip(): manifest_packages.add(h.strip().lower())

            if not content: continue

            if in_non_prod_dir and not is_req_test_file:
                continue

            if p_lower.endswith("requirements.txt") or is_req_test_file:
                for line in content.splitlines():
                    pkg = re.split(r"[>=<!;\[\s]", line.strip())[0].strip().lower()
                    if pkg and not pkg.startswith("#"):
                        if is_req_test_file and pkg not in _TEST_ONLY_HINTS:
                            continue
                        manifest_packages.add(pkg)
            elif p_lower.endswith("package.json") and not in_non_prod_dir:
                import json
                try:
                    data = json.loads(content)
                    for dep_dict in [data.get("dependencies", {}), data.get("devDependencies", {})]:
                        manifest_packages.update(k.lower() for k in dep_dict)
                except Exception:
                    pass
            elif p_lower.endswith("cargo.toml") and not in_non_prod_dir:
                for line in content.splitlines():
                    line = line.strip()
                    if line.startswith("[") or "=" not in line: continue
                    pkg = line.split("=")[0].strip().strip('"\'').lower()
                    if pkg and not pkg.startswith("#"): manifest_packages.add(pkg)
                    
        classifier = IntelligenceClassifier()
        
        metadata = {
            "has_modules": False,
            "is_monorepo": False,
            "deployable_units": 0,
            "rpc_boundaries": False,
            "monolith_entrypoint": False,
            "is_layered": False,
            "is_server_runtime": False,
            "is_language_runtime": False,
            "is_tool": False,
            "is_cli": False,
            "has_lib_exports": False,
            "languages": list(set(f[1] for f in files if f[1]))
        }
        
        has_api_layer = False
        has_service_layer = False
        has_data_layer = False
        deployable_dirs = set()

        for path, lang, file_kind, content, _, _, _, _, _ in files:
            p_lower = (path or "").lower()
            if not content: continue

            # Layer detection
            if any(k in p_lower for k in ("/api/", "/routes/", "/controllers/", "/views/")):
                has_api_layer = True
            if any(k in p_lower for k in ("/services/", "/service/", "/domain/", "/usecases/")):
                has_service_layer = True
            if any(k in p_lower for k in ("/models/", "/schemas/", "/db/", "/entities/", "/repositories/")):
                has_data_layer = True

            # Entrypoint detection
            role = determine_source_role(path)
            if role == SourceRole.RUNTIME_ENTRYPOINT:
                metadata["monolith_entrypoint"] = True

            # Deployables (subproject package manifests)
            parts = PurePosixPath(path).parts
            if len(parts) > 1 and parts[-1] in ("package.json", "requirements.txt", "cargo.toml", "pom.xml", "dockerfile"):
                deployable_dirs.add(parts[0])
            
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
                metadata["has_lib_exports"] = True

        metadata["is_layered"] = has_api_layer and (has_service_layer or has_data_layer)
        if len(deployable_dirs) > 1:
            metadata["is_monorepo"] = True
            metadata["deployable_units"] = len(deployable_dirs)

        
        # Build evidence
        for path, lang, file_kind, content, _, is_gen, is_vendor, imports, _ in files:
            p_lower_ev = (path or "").lower()
            if lang == "Dockerfile": manifest_packages.add("docker")
            if p_lower_ev.endswith("next.config.js") or p_lower_ev.endswith("next.config.ts"):
                manifest_packages.add("next")
            if p_lower_ev.endswith("tailwind.config.ts") or p_lower_ev.endswith("tailwind.config.js"):
                manifest_packages.add("tailwindcss")
            if p_lower_ev.endswith("kubernetes.yml") or p_lower_ev.endswith("kubernetes.yaml") or "k8s" in p_lower_ev:
                manifest_packages.add("kubernetes")
            if is_gen or is_vendor: continue
            role = determine_source_role(path)

            if role == SourceRole.RUNTIME_ENTRYPOINT:
                classifier.add_evidence(Evidence(
                    repository_id=repository_id,
                    file_path=path,
                    line_start=1,
                    line_end=1,
                    source_role=role,
                    language=lang,
                    entity_name=PurePosixPath(path).name,
                    entity_type=EntityType.INTERNAL_MODULE,
                    evidence_kind=EvidenceKind.RUNTIME_ENTRYPOINT,
                    production_relevance=True,
                    confidence=Confidence.VERIFIED,
                    explanation=f"Runtime entrypoint: {path}"
                ))
            
            # Provider checks (naive implementations)
            if role in (SourceRole.PRODUCTION_SOURCE, SourceRole.RUNTIME_ENTRYPOINT) and content:
                for fw in FRAMEWORKS:
                    if f"class {fw.title()}" in content or f"def {fw.title()}(" in content:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1,
                            line_end=1,
                            source_role=role,
                            language=lang,
                            entity_name=fw,
                            entity_type=EntityType.EXTERNAL_FRAMEWORK,
                            evidence_kind=EvidenceKind.FRAMEWORK_IMPLEMENTATION,
                            production_relevance=True,
                            confidence=Confidence.VERIFIED,
                            explanation=f"Implements {fw}"
                        ))
            
            # Internal modules
            # E.g. fastapi/routing.py => fastapi.routing
            parts = PurePosixPath(path).parts
            if len(parts) > 1 and parts[0] != "tests":
                internal_name = f"{parts[0]}.{PurePosixPath(path).stem}"
                classifier.add_evidence(Evidence(
                    repository_id=repository_id,
                    file_path=path,
                    line_start=1, line_end=1,
                    source_role=role, language=lang,
                    entity_name=internal_name,
                    entity_type=EntityType.INTERNAL_MODULE,
                    evidence_kind=EvidenceKind.INTERNAL_SYMBOL,
                    production_relevance=True,
                    confidence=Confidence.VERIFIED,
                    explanation="Internal repository module"
                ))
            
            # Stdlib & Framework imports
            raw_imports_list = []
            if imports:
                raw_imports_list = re.split(r'[\r\n,]+', imports)
            elif content and role in (SourceRole.PRODUCTION_SOURCE, SourceRole.RUNTIME_ENTRYPOINT):
                py_imps = re.findall(r'^(?:from|import)\s+([a-zA-Z0-9_]+)', content, re.MULTILINE)
                js_imps = re.findall(r'''(?:from|import)\s+['"]([@a-zA-Z0-9_\-\./]+)['"]''', content)
                raw_imports_list = py_imps + [m.split('/')[0] for m in js_imps]

            if raw_imports_list:
                for raw_imp in raw_imports_list:
                    raw_imp = raw_imp.strip()
                    if not raw_imp:
                        continue
                    cleaned = raw_imp
                    if cleaned.startswith("import "):
                        cleaned = cleaned[7:].strip()
                    elif cleaned.startswith("from "):
                        cleaned = cleaned[5:].split()[0].strip()

                    imp_lower = cleaned.lower()
                    if "springframework" in imp_lower:
                        imp = "spring"
                    else:
                        imp = imp_lower.split(".")[0]

                    if imp in STD_LIB_PYTHON:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1, line_end=1,
                            source_role=role, language=lang,
                            entity_name=imp,
                            entity_type=EntityType.STANDARD_LIBRARY,
                            evidence_kind=EvidenceKind.STANDARD_LIBRARY_USAGE,
                            production_relevance=(role in (SourceRole.PRODUCTION_SOURCE, SourceRole.RUNTIME_ENTRYPOINT)),
                            confidence=Confidence.VERIFIED,
                            explanation="Standard library"
                        ))
                    elif imp in FRAMEWORKS:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1, line_end=1,
                            source_role=role, language=lang,
                            entity_name=imp,
                            entity_type=EntityType.EXTERNAL_FRAMEWORK,
                            evidence_kind=EvidenceKind.ACTUAL_USAGE,
                            production_relevance=(role in (SourceRole.PRODUCTION_SOURCE, SourceRole.RUNTIME_ENTRYPOINT)),
                            confidence=Confidence.VERIFIED,
                            explanation="Imported in source"
                        ))

            # Testing frameworks (strict import/manifest evidence only — never raw substring search in prose)
            if role != SourceRole.DOCUMENTATION:
                is_test_role = role in (SourceRole.TEST, SourceRole.FIXTURE)
                imp_tokens = set()
                if imports_list:
                    for raw_imp in imports_list.splitlines():
                        imp_tokens.add(raw_imp.strip().lower())
                for t_fw in TESTING:
                    matched_imp = any(
                        tok == t_fw
                        or tok.startswith(f"{t_fw}.")
                        or tok.startswith(f"import {t_fw}")
                        or tok.startswith(f"from {t_fw}")
                        or (t_fw == "junit" and "org.junit" in tok)
                        or (t_fw == "testify" and "stretchr/testify" in tok)
                        for tok in imp_tokens
                    )
                    matched_pat = False
                    if not matched_imp and content and is_test_role:
                        pat = _TESTING_IMPORT_PATTERNS.get(t_fw)
                        if pat and pat.search(content):
                            matched_pat = True
                    if matched_imp or matched_pat:
                        classifier.add_evidence(Evidence(
                            repository_id=repository_id,
                            file_path=path,
                            line_start=1, line_end=1,
                            source_role=role, language=lang,
                            entity_name=t_fw,
                            entity_type=EntityType.TESTING_FRAMEWORK,
                            evidence_kind=EvidenceKind.ACTUAL_USAGE if is_test_role else EvidenceKind.TEST_USAGE,
                            production_relevance=False,
                            confidence=Confidence.VERIFIED if (matched_imp or is_test_role) else Confidence.INFERRED,
                            explanation=f"Imported/configured {t_fw}"
                        ))
                    
        # Dependencies (distinguish frameworks, testing deps, and regular packages)
        for pkg in manifest_packages:
            if pkg in TESTING or pkg in ("junit-jupiter", "junit-jupiter-api", "jest-cli"):
                canonical = "junit" if "junit" in pkg else ("jest" if "jest" in pkg else pkg)
                e_type = EntityType.TESTING_FRAMEWORK
                pkg_name = canonical
            elif pkg in FRAMEWORKS:
                e_type = EntityType.EXTERNAL_FRAMEWORK
                pkg_name = pkg
            else:
                e_type = EntityType.EXTERNAL_PACKAGE
                pkg_name = pkg
            classifier.add_evidence(Evidence(
                repository_id=repository_id,
                file_path="manifest",
                line_start=1, line_end=1,
                source_role=SourceRole.CONFIGURATION,
                language=None,
                entity_name=pkg_name,
                entity_type=e_type,
                evidence_kind=EvidenceKind.RUNTIME_DEPENDENCY,
                production_relevance=(e_type != EntityType.TESTING_FRAMEWORK),
                confidence=Confidence.INFERRED,
                explanation="Declared in manifest"
            ))
            
        for k, v in metadata.items():
            classifier.set_metadata(k, v)
            
        result = classifier.classify()
        
        return self._format_result(result)
        
    def _format_result(self, res: ClassificationResult) -> dict:
        stack = {}
        
        # Build categories from evidence explicitly
        for e in res.evidence:
            if not e.production_relevance and e.entity_type != EntityType.TESTING_FRAMEWORK:
                continue
                
            cat = None
            _FRONTEND = {"react", "vue", "next", "nuxt", "svelte", "tailwindcss", "tailwind", "typescript"}
            _QUEUE = {"celery", "rq", "dramatiq", "kafka", "rabbitmq", "bull", "beanstalkd"}
            _INFRA = {"docker", "kubernetes", "k8s", "terraform", "ansible", "helm"}
            _DB = {"postgres", "postgresql", "mysql", "mongodb", "redis", "sqlite", "dynamodb", "cassandra", "sqlalchemy"}
            _AI = {"tensorflow", "pytorch", "scikit-learn", "sklearn", "keras", "huggingface", "transformers"}
            nm = e.entity_name.lower()

            if e.entity_type == EntityType.TESTING_FRAMEWORK:
                cat = "Testing Framework"
            elif e.evidence_kind == EvidenceKind.FRAMEWORK_IMPLEMENTATION:
                cat = "Framework Implementation"
            elif nm in _DB:
                cat = "Database"
            elif nm in _FRONTEND:
                cat = "Frontend"
            elif nm in _INFRA:
                cat = "Infra"
            elif nm in _QUEUE:
                cat = "Queue"
            elif nm in _AI:
                cat = "AI/ML"
            elif e.evidence_kind == EvidenceKind.ACTUAL_USAGE and e.entity_type == EntityType.EXTERNAL_FRAMEWORK:
                if res.primary_framework and nm == res.primary_framework.lower():
                    cat = "Framework Implementation"
                else:
                    cat = "Framework Support"
            elif e.evidence_kind == EvidenceKind.ACTUAL_USAGE:
                cat = "Direct Integrations"
            elif e.evidence_kind == EvidenceKind.RUNTIME_DEPENDENCY:
                cat = "Dependencies"
                
            if cat:
                if cat not in stack:
                    stack[cat] = []
                _DISPLAY_NAMES = {
                    "fastapi": "FastAPI", "django": "Django", "flask": "Flask",
                    "next": "Next.js", "next.js": "Next.js", "nextjs": "Next.js",
                    "react": "React", "vue": "Vue", "nuxt": "Nuxt", "svelte": "Svelte",
                    "spring": "Spring", "express": "Express", "nestjs": "NestJS",
                    "tensorflow": "TensorFlow", "pytorch": "PyTorch",
                    "celery": "Celery", "docker": "Docker", "kubernetes": "Kubernetes",
                    "pytest": "pytest", "unittest": "unittest", "jest": "Jest",
                    "sqlalchemy": "SQLAlchemy", "pydantic": "Pydantic",
                    "starlette": "Starlette", "uvicorn": "Uvicorn",
                    "tailwind": "Tailwind CSS", "tailwindcss": "Tailwind CSS",
                    "typescript": "TypeScript", "webpack": "Webpack",
                    "redis": "Redis", "postgres": "Postgres", "postgresql": "Postgres", "mysql": "MySQL",
                    "mongodb": "MongoDB", "github-actions": "GitHub Actions",
                    "click": "Click", "typer": "Typer",
                }
                display_name = _DISPLAY_NAMES.get(e.entity_name.lower(), e.entity_name)
                # Avoid duplicates
                if not any(i["name"] == display_name for i in stack[cat]):
                    stack[cat].append({
                        "name": display_name,
                        "status": "VERIFIED" if e.confidence == Confidence.VERIFIED else "INFERRED",
                        "confidence": 1.0 if e.confidence == Confidence.VERIFIED else 0.5,
                        "evidence": [e.explanation]
                    })
                    
        return {
            "repo_type": res.repo_category,
            "repo_category": res.repo_category,
            "architecture_pattern": res.architecture,
            "architecture_pattern_confidence": 95 if res.confidence == Confidence.VERIFIED else 50,
            "architecture_evidence": [],
            "primary_framework": res.primary_framework,
            "stack": stack,
            "testing_frameworks": res.testing_frameworks,
            "repo_type_confidence": 95
        }
        
    def _empty_result(self) -> dict:
        return {
            "repo_type": "UNKNOWN",
            "repo_category": "UNKNOWN",
            "architecture_pattern": "UNKNOWN",
            "primary_framework": None,
            "stack": {},
            "testing_frameworks": [],
            "repo_type_confidence": 0
        }
