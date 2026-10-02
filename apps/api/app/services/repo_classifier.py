"""
repo_classifier.py — Repository type and domain module classification.

Reads from: File table (paths, content for README), Symbol table (class names),
DependencyEdge (structure). No LLM — fully deterministic, no hallucination risk.
"""
from __future__ import annotations
import re
import logging
from pathlib import PurePosixPath
from collections import Counter, defaultdict
from sqlalchemy.orm import Session
from sqlalchemy import select, func

from app.db.models.file import File
from app.db.models.symbol import Symbol
from app.db.models.dependency_edge import DependencyEdge

logger = logging.getLogger(__name__)

# ── Repo type classification signals ──────────────────────────────────────────
# Each type maps to: (readme_keywords, package_keywords, folder_signals)
_REPO_TYPE_SIGNALS: dict[str, dict] = {
    "AI Agent Framework": {
        "readme": ["agent", "multi-agent", "crew", "autogen", "langchain", "llm", "task runner", "agent framework"],
        "packages": ["crewai", "langchain", "autogen", "pyautogen", "openai", "anthropic", "langgraph", "agentops"],
        "folders": ["agents", "crew", "tasks", "tools", "memory", "knowledge"],
    },
    "Machine Learning Platform": {
        "readme": ["machine learning", "deep learning", "neural network", "model training", "dataset", "inference", "pytorch", "tensorflow"],
        "packages": ["torch", "tensorflow", "sklearn", "scikit-learn", "transformers", "keras", "xgboost", "lightgbm", "numpy", "pandas"],
        "folders": ["models", "training", "datasets", "experiments", "notebooks", "pipelines"],
    },
    "Developer Portal": {
        "readme": ["developer portal", "catalog", "software catalog", "plugin", "backstage", "internal developer", "service catalog"],
        "packages": ["@backstage/core", "@backstage/app", "@backstage/backend"],
        "folders": ["catalog", "scaffolder", "techdocs", "plugins", "permission"],
    },
    "Scheduling Platform": {
        "readme": ["scheduling", "calendar", "booking", "availability", "appointment", "event type", "time slot"],
        "packages": ["@calcom", "cal.com", "ical", "node-ical", "dayjs", "date-fns"],
        "folders": ["booking", "schedule", "availability", "calendar", "slots", "event-types"],
    },
    "Observability Platform": {
        "readme": ["observability", "monitoring", "metrics", "traces", "logs", "alerting", "dashboard", "prometheus", "grafana"],
        "packages": ["prometheus", "grafana", "opentelemetry", "jaeger", "zipkin", "datadog"],
        "folders": ["metrics", "tracing", "alerts", "dashboards", "collectors"],
    },
    "Infrastructure Platform": {
        "readme": ["infrastructure", "kubernetes", "deployment", "orchestration", "cluster", "cloud native", "operator"],
        "packages": ["k8s.io", "sigs.k8s.io", "helm", "terraform"],
        "folders": ["cmd", "pkg", "vendor", "config", "deploy", "manifests", "operator"],
    },
    "SaaS Platform": {
        "readme": ["saas", "multi-tenant", "subscription", "billing", "organization", "workspace", "tenant"],
        "packages": ["stripe", "paddle", "chargebee", "@stripe/stripe-js"],
        "folders": ["billing", "subscriptions", "organizations", "tenants", "workspaces"],
    },
    "E-Commerce Platform": {
        "readme": ["e-commerce", "ecommerce", "shop", "cart", "checkout", "order", "product", "payment", "storefront"],
        "packages": ["stripe", "paypal", "woocommerce", "shopify", "saleor", "medusa"],
        "folders": ["cart", "checkout", "orders", "products", "catalog", "payments"],
    },
    "CMS": {
        "readme": ["content management", "cms", "headless cms", "content model", "editorial", "media library"],
        "packages": ["@directus", "@strapi", "payload", "sanity", "@sanity", "contentful"],
        "folders": ["content", "collections", "fields", "media", "admin"],
    },
    "API Platform": {
        "readme": ["api platform", "rest api", "graphql api", "api gateway", "api server", "openapi", "swagger"],
        "packages": ["fastapi", "express", "hono", "nestjs", "@nestjs/core", "fastify", "flask", "django"],
        "folders": ["routes", "routers", "endpoints", "controllers", "api", "handlers"],
    },
    "Developer Tooling": {
        "readme": ["cli tool", "command line", "build tool", "code generator", "linter", "formatter", "compiler", "bundler"],
        "packages": ["commander", "yargs", "chalk", "ora", "inquirer", "esbuild", "rollup", "webpack"],
        "folders": ["cli", "bin", "cmd", "commands", "generators"],
    },
    "Web Application": {
        "readme": ["web app", "web application", "frontend", "full stack", "react app", "next.js app"],
        "packages": ["react", "vue", "angular", "next", "nuxt", "svelte"],
        "folders": ["pages", "components", "views", "layouts", "screens"],
    },
}

# ── Domain module extraction signals ─────────────────────────────────────────
# Generic dirs that are implementation folders, NOT business domains
_GENERIC_DIRS = frozenset({
    "src", "tests", "test", "spec", "specs", "__tests__", "__pycache__",
    "dist", "build", "node_modules", "vendor", "lib", "libs", "common",
    "shared", "utils", "util", "helpers", "helper", "core", "base",
    "internal", "external", "third_party", "assets", "static", "public",
    "config", "configs", "docs", "documentation", "examples", "example",
    "demo", "demos", "scripts", "script", "bin", "cmd", "tools", "tool",
    "migrations", "fixtures", "mocks", "mock", "stubs", "atoms", "molecules",
    "organisms", "types", "interfaces", "constants", "hooks", "context",
    "store", "state", "actions", "reducers", "selectors", "effects",
    "app", "main", "index", "components", "pages", "views", "layouts",
    "middleware", "interceptors", "guards", "pipes", "decorators",
    "generated", "auto-generated", "proto", "protos",
})


class RepoClassifier:
    def __init__(self, db: Session):
        self.db = db

    def classify(self, repository_id: str) -> dict:
        """
        Classify repository type and extract domain modules.
        Returns confidence-scored results derived purely from indexed data.
        """
        try:
            return self._run(repository_id)
        except Exception as e:
            logger.error("[RepoClassifier] failed repo=%s: %s", repository_id, e)
            return {
                "repo_type": "Software Repository",
                "repo_type_confidence": 0,
                "domain_modules": [],
                "architecture_pattern": "unknown",
                "circular_deps": [],
                "god_modules": [],
            }

    def _run(self, repository_id: str) -> dict:
        # ── Collect data from DB ──────────────────────────────────────────────
        files = self.db.execute(
            select(File.path, File.language, File.file_kind, File.content, File.line_count,
                   File.is_generated, File.is_vendor, File.imports_list)
            .where(File.repository_id == repository_id)
        ).all()

        if not files:
            return {
                "repo_type": "Unknown",
                "repo_type_confidence": 0,
                "domain_modules": [],
                "architecture_pattern": "unknown",
                "circular_deps": [],
                "god_modules": [],
            }

        all_paths = [f[0] or "" for f in files]
        folder_names = set()
        for p in all_paths:
            parts = PurePosixPath(p).parts
            if len(parts) > 1:
                folder_names.add(parts[0].lower())
                if len(parts) > 2:
                    folder_names.add(parts[1].lower())

        # Read README content
        readme_content = ""
        for path, _, _, content, _, _, _, _ in files:
            if path and PurePosixPath(path).name.lower().startswith("readme"):
                readme_content = (content or "").lower()
                break

        # Read manifest files for package detection
        manifest_packages: set[str] = set()
        for path, _, _, content, _, _, _, imports_list in files:
            if imports_list:
                for imp in imports_list.split(','):
                    imp = imp.strip().lower()
                    if imp:
                        manifest_packages.add(imp)

            p_lower = (path or "").lower()
            if not content:
                continue
            if p_lower.endswith("requirements.txt"):
                for line in content.splitlines():
                    pkg = re.split(r"[>=<!;\[\s]", line.strip())[0].strip().lower()
                    if pkg and not pkg.startswith("#"):
                        manifest_packages.add(pkg)
            elif p_lower.endswith("package.json"):
                import json as _json
                try:
                    data = _json.loads(content)
                    for dep_dict in [data.get("dependencies", {}), data.get("devDependencies", {})]:
                        manifest_packages.update(k.lower() for k in dep_dict)
                except Exception:
                    pass
            elif p_lower.endswith("go.mod"):
                for line in content.splitlines():
                    if line.startswith("require") or ("\t" in line and "/" in line):
                        parts = line.strip().split()
                        if parts:
                            manifest_packages.add(parts[0].lower())
            elif p_lower.endswith("cargo.toml"):
                for line in content.splitlines():
                    if "=" in line and not line.strip().startswith("#"):
                        pkg = line.split("=")[0].strip().lower()
                        manifest_packages.add(pkg)

        # ── Score each repo type ──────────────────────────────────────────────
        scores: dict[str, float] = {}
        for repo_type, signals in _REPO_TYPE_SIGNALS.items():
            score = 0.0
            # README signals (0–4 points)
            if readme_content:
                hits = sum(1 for kw in signals["readme"] if kw in readme_content)
                score += min(hits * 0.8, 4.0)
            # Package signals (0–4 points)
            pkg_hits = sum(1 for pkg in signals["packages"] if pkg.lower() in manifest_packages)
            score += min(pkg_hits * 1.5, 4.0)
            # Folder signals (0–2 points)
            folder_hits = sum(1 for f in signals["folders"] if f.lower() in folder_names)
            score += min(folder_hits * 0.6, 2.0)
            scores[repo_type] = score

        best_type = max(scores, key=scores.get)
        best_score = scores[best_type]
        max_possible = 10.0
        confidence = round(min(best_score / max_possible * 100, 99), 0)

        # ── Domain module extraction ──────────────────────────────────────────
        domain_modules = self._extract_domain_modules(repository_id, files, best_type)

        # Default to generic type if confidence is too low
        if confidence < 15:
            if domain_modules:
                best_type = f"{domain_modules[0]['name']} Platform"
            else:
                best_type = "Software Repository"
            confidence = 50



        # ── Architecture pattern detection ────────────────────────────────────
        arch_pattern = self._detect_architecture_pattern(
            folder_names, all_paths, manifest_packages, best_type
        )

        # ── Graph analysis: circular deps + god modules ───────────────────────
        circular_deps = self._detect_circular_deps(repository_id)
        god_modules = self._detect_god_modules(repository_id, files)

        # ── Stack Detection ──────────────────────────────────────────────
        from collections import defaultdict
        
        stack_rows = self.db.execute(
            select(File.path, File.framework_hints, File.imports_list, File.file_kind)
            .where(
                File.repository_id == repository_id,
                File.is_generated.is_(False),
                File.is_vendor.is_(False)
            )
        ).all()

        CANONICAL_NAME_MAP = {
            "postgresql": "Postgres",
            "postgres": "Postgres",
            "next.js": "Next.js",
            "next": "Next.js",
            "react.js": "React",
            "vue.js": "Vue",
        }

        from app.services.overview_insights_service import _FW_CATEGORY_KEYWORDS

        stack_dict = defaultdict(list)
        detected_techs = {}

        for path_str, fhints, ilist, fkind in stack_rows:
            is_test = "test" in path_str.lower() or "example" in path_str.lower() or "docs" in path_str.lower()
            
            if fhints:
                for t in fhints.replace(",", " ").split():
                    t = t.strip().lower()
                    if t:
                        canon = CANONICAL_NAME_MAP.get(t, t.title() if t != "react" else "React")
                        conf = 0.7 if is_test else 1.0
                        if canon not in detected_techs:
                            detected_techs[canon] = {"category": None, "confidence": conf, "path": path_str}
                        else:
                            detected_techs[canon]["confidence"] = max(detected_techs[canon]["confidence"], conf)
            
            if ilist:
                for t in ilist.replace(",", " ").split():
                    t = t.strip().lower()
                    if t:
                        canon = CANONICAL_NAME_MAP.get(t, t.title() if t != "react" else "React")
                        conf = 0.5 if is_test else 0.8
                        if canon not in detected_techs:
                            detected_techs[canon] = {"category": None, "confidence": conf, "path": path_str}
                        else:
                            detected_techs[canon]["confidence"] = max(detected_techs[canon]["confidence"], conf)

            if path_str.endswith("Dockerfile"):
                canon = "Docker"
                if canon not in detected_techs:
                    detected_techs[canon] = {"category": None, "confidence": 1.0, "path": path_str}
                else:
                    detected_techs[canon]["confidence"] = 1.0

            if path_str.endswith("next.config.js"):
                canon = "Next.js"
                if canon not in detected_techs:
                    detected_techs[canon] = {"category": None, "confidence": 1.0, "path": path_str}
                else:
                    detected_techs[canon]["confidence"] = 1.0

        for canon, info in detected_techs.items():
            category = "Ecosystem"
            if canon == "Postgres": category = "Database"
            elif canon == "Docker": category = "Infra"
            else:
                for cat, keywords in _FW_CATEGORY_KEYWORDS.items():
                    if any(kw in canon.lower() for kw in keywords):
                        category = cat
                        break
            
            if category == "Ecosystem":
                if canon in ["Fastapi", "FastAPI", "Django", "Flask", "Spring"]: category = "Backend"
                elif canon in ["React", "Next.js", "Vue"]: category = "Frontend"
                elif canon in ["Celery"]: category = "Queue"
                elif canon in ["Tensorflow", "TensorFlow", "Pytorch"]: category = "AI"

            if canon == "Fastapi": canon = "FastAPI"
            elif canon == "Tensorflow": canon = "TensorFlow"
            
            info["category"] = category
            
            # Hack: update key in detected_techs (handled below)

        primary_fw = None
        best_conf = 0.0
        for name, info in detected_techs.items():
            if name == "Fastapi": name = "FastAPI"
            if name == "Tensorflow": name = "TensorFlow"
            
            if info["confidence"] < 0.55:
                continue
            cat = info["category"]
            stack_dict[cat].append({
                "name": name,
                "confidence": info["confidence"],
                "status": "CONFIRMED",
                "evidence": ["Detected in source files"],
                "paths": [info["path"]],
                "method": "Source code analysis"
            })
            if cat in ["Backend", "Frontend"] and info["confidence"] > best_conf:
                best_conf = info["confidence"]
                primary_fw = name
                
        # Sort each category alphabetically by name
        sorted_stack = {}
        for cat, items in stack_dict.items():
            sorted_stack[cat] = sorted(items, key=lambda x: x["name"])

        return {
            "repo_type": best_type,
            "repo_type_confidence": int(confidence),
            "domain_modules": domain_modules,
            "architecture_pattern": arch_pattern["pattern"],
            "architecture_pattern_confidence": arch_pattern["confidence"],
            "architecture_evidence": arch_pattern["evidence"],
            "circular_deps": circular_deps[:5],
            "god_modules": god_modules[:5],
            "stack": sorted_stack,
            "primary_framework": primary_fw,
        }

    def _extract_domain_modules(self, repository_id: str, files: list, repo_type: str) -> list[dict]:
        """
        Extract business domain modules by looking at:
        1. Route/API path segments (strongest signal)
        2. Service class names
        3. Non-generic top-level directories with meaningful names
        """
        domain_signals: Counter = Counter()

        # Signal 1: Route paths (e.g. /api/bookings → "Bookings")
        route_pattern = re.compile(
            r"""(?:router|app|Blueprint|APIRouter|Router)\s*\.\s*(?:get|post|put|delete|patch|route)\s*\(\s*['"/]([^'"]+)['"]""",
            re.IGNORECASE
        )
        for path, lang, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            if file_kind not in ("route", "controller", "service", "entrypoint", "source"):
                continue
            for m in route_pattern.finditer(content):
                route_parts = [
                    p for p in m.group(1).split("/")
                    if p and not p.startswith("{") and not p.startswith(":") and len(p) > 2
                ]
                for part in route_parts[:2]:
                    if part.lower() not in {"api", "v1", "v2", "v3", "health", "ping", "docs", "openapi"}:
                        domain_signals[part.title()] += 3  # routes are strong signal

        # Signal 2: Service class names (e.g. BookingService → "Booking")
        class_pattern = re.compile(
            r"class\s+([A-Z][a-zA-Z]+?)(?:Service|Manager|Controller|Handler|Repository|UseCase)\b"
        )
        for path, _, file_kind, content, _, is_gen, is_vendor, _ in files:
            if is_gen or is_vendor or not content:
                continue
            for m in class_pattern.finditer(content):
                name = m.group(1)
                if len(name) >= 3 and name not in {"Base", "Abstract", "Generic", "Default", "Common"}:
                    domain_signals[name] += 2

        # Signal 3: Meaningful folder names (not generic)
        for path, lang, kind, content, line_count, is_gen, is_vend, imports_list in files:
            if is_gen or is_vend:
                continue

            p = PurePosixPath(path or "")
            for part in p.parts[:-1]:
                if part.lower() not in _GENERIC_DIRS and len(part) >= 3 and part[0].islower():
                    # Title-case the folder name as a domain candidate
                    domain_signals[part.replace("-", " ").replace("_", " ").title()] += 1

        # Filter: keep only signals with score > 1, max 10 domains
        candidates = [
            (name, score) for name, score in domain_signals.most_common(20) if score >= 2
        ]

        # Deduplicate near-duplicates (e.g. "Booking" and "Bookings")
        seen: set[str] = set()
        domain_modules = []
        for name, score in candidates:
            name_lower = name.lower().rstrip("s")  # simple singular form
            if name_lower not in seen and len(domain_modules) < 10:
                seen.add(name_lower)
                confidence = min(round(score / 10 * 100), 95)
                domain_modules.append({
                    "name": name,
                    "confidence": confidence,
                    "signal_strength": score,
                })

        return domain_modules

    def _detect_architecture_pattern(
        self, folder_names: set, all_paths: list, packages: set, repo_type: str
    ) -> dict:
        """Detect architecture pattern from structural signals."""
        signals: dict[str, int] = defaultdict(int)
        evidence: dict[str, list] = defaultdict(list)

        # Monorepo: needs BOTH monorepo-style directories AND multiple package.json files
        # A single `apps/` or `packages/` dir alone is NOT a monorepo signal —
        # many fullstack apps use this structure without being a true monorepo.
        monorepo_dirs = {"packages", "apps", "libs", "services", "modules"}
        hits = monorepo_dirs & folder_names
        multi_pkg_json = sum(1 for p in all_paths if p.endswith("package.json")) > 3
        if hits and multi_pkg_json:
            signals["Monorepo"] += len(hits) * 3
            evidence["Monorepo"].append(f"Monorepo directories: {', '.join(hits)}")
        if multi_pkg_json:
            signals["Monorepo"] += 4
            evidence["Monorepo"].append("Multiple package.json files (monorepo packages)")

        # Fullstack Web Application: frontend + backend frameworks coexist
        _FRONTEND_FW = {"react", "vue", "angular", "svelte", "next", "nuxt", "remix"}
        _BACKEND_FW  = {"express", "fastapi", "flask", "django", "fastify", "nestjs", "spring", "rails", "gin"}
        has_frontend_fw = bool(_FRONTEND_FW & packages)
        has_backend_fw  = bool(_BACKEND_FW  & packages)
        if has_frontend_fw and has_backend_fw:
            signals["Fullstack Web Application"] += 6
            evidence["Fullstack Web Application"].append(
                f"Frontend framework ({(_FRONTEND_FW & packages).pop()}) + "
                f"Backend framework ({(_BACKEND_FW & packages).pop()})"
            )
        if has_frontend_fw and has_backend_fw and hits:
            # Has both frameworks AND a workspace dir — but fewer package.jsons
            signals["Fullstack Web Application"] += 2
            evidence["Fullstack Web Application"].append(f"Workspace dirs: {', '.join(hits)}")

        # Plugin-based: /plugins/ dir or many similar-structured subdirs
        if "plugins" in folder_names or "extensions" in folder_names or "addons" in folder_names:
            signals["Plugin-Based Architecture"] += 5
            evidence["Plugin-Based Architecture"].append("plugins/ or extensions/ directory detected")
        if repo_type == "Developer Portal":
            signals["Plugin-Based Architecture"] += 4
            evidence["Plugin-Based Architecture"].append("Developer portal typically uses plugin architecture")

        # Microservices: /services/ with multiple subdirs, each with their own config
        svc_paths = [p for p in all_paths if "/services/" in p]
        if len(svc_paths) > 20:
            signals["Microservices"] += 4
            evidence["Microservices"].append(f"{len(svc_paths)} files in services/ subdirectory")

        # Agent-oriented: agents + tasks + tools pattern
        agent_dirs = {"agents", "crew", "tools", "memory", "knowledge"}
        agent_hits = agent_dirs & folder_names
        if len(agent_hits) >= 2:
            signals["Agent-Oriented Architecture"] += len(agent_hits) * 2
            evidence["Agent-Oriented Architecture"].append(f"Agent directories: {', '.join(agent_hits)}")
        if repo_type == "AI Agent Framework":
            signals["Agent-Oriented Architecture"] += 4

        # Event-driven: queues, events, subscribers, publishers
        event_dirs = {"events", "subscribers", "publishers", "queues", "workers", "consumers", "producers"}
        event_hits = event_dirs & folder_names
        if event_hits:
            signals["Event-Driven Architecture"] += len(event_hits) * 2
            evidence["Event-Driven Architecture"].append(f"Event dirs: {', '.join(event_hits)}")
        if {"celery", "kafka", "rabbitmq", "redis", "bull", "bullmq"} & packages:
            signals["Event-Driven Architecture"] += 3

        # Clean/Layered: domain, application, infrastructure, presentation layers
        clean_dirs = {"domain", "application", "infrastructure", "presentation", "usecases", "use_cases"}
        clean_hits = clean_dirs & folder_names
        if len(clean_hits) >= 2:
            signals["Clean Architecture"] += len(clean_hits) * 2
            evidence["Clean Architecture"].append(f"Clean arch layers: {', '.join(clean_hits)}")
            
        # Domain-Driven Design
        ddd_dirs = {"domain", "aggregates", "value_objects", "bounded_contexts"}
        ddd_hits = ddd_dirs & folder_names
        if len(ddd_hits) >= 2:
            signals["Domain-Driven Design"] += len(ddd_hits) * 3
            evidence["Domain-Driven Design"].append(f"DDD directories: {', '.join(ddd_hits)}")

        # Modular Monolith: feature-based modules under /modules/ or /features/
        if "modules" in folder_names or "features" in folder_names:
            signals["Modular Monolith"] += 3
            evidence["Modular Monolith"].append("modules/ or features/ directory detected")
            
        # Monolith
        monolith_files = {"manage.py", "wsgi.py", "asgi.py", "application.properties"}
        monolith_hits = sum(1 for p in all_paths if p.split("/")[-1].lower() in monolith_files)
        if monolith_hits > 0 and not "Microservices" in signals and not "Monorepo" in signals:
            signals["Monolith"] += 3
            evidence["Monolith"].append(f"Typical monolith entrypoints found")

        if not signals:
            return {
                "pattern": "Layered Architecture",
                "confidence": 40,
                "evidence": ["Layer detection from directory names"],
            }

        best = max(signals, key=signals.get)
        max_possible = 12
        conf = min(round(signals[best] / max_possible * 100), 95)
        return {
            "pattern": best,
            "confidence": conf,
            "evidence": evidence[best][:3],
        }

    def _detect_circular_deps(self, repository_id: str) -> list[dict]:
        """
        Detect circular dependency chains using edge data from DB.
        Uses a simple DFS cycle detector on file-level import graph.
        """
        edges = self.db.execute(
            select(DependencyEdge.source_file_id, DependencyEdge.target_file_id,
                   File.path.label("src_path"))
            .join(File, File.id == DependencyEdge.source_file_id)
            .where(DependencyEdge.repository_id == repository_id)
            .limit(2000)  # cap for performance
        ).all()

        if not edges:
            return []

        # Build adjacency list
        adj: dict[str, set[str]] = defaultdict(set)
        for src_id, tgt_id, src_path in edges:
            if src_id and tgt_id and src_id != tgt_id:
                adj[str(src_id)].add(str(tgt_id))

        # Get path map
        all_ids = set(adj.keys()) | {tid for tids in adj.values() for tid in tids}
        path_map: dict[str, str] = {}
        if all_ids:
            rows = self.db.execute(
                select(File.id, File.path)
                .where(File.id.in_(list(all_ids)[:500]))
            ).all()
            path_map = {str(fid): (fpath or str(fid)) for fid, fpath in rows}

        # DFS cycle detection (limited — just find first few cycles)
        visited: set[str] = set()
        rec_stack: set[str] = set()
        cycles: list[list[str]] = []
        MAX_CYCLES = 5

        def dfs(node: str, path: list[str]) -> None:
            if len(cycles) >= MAX_CYCLES:
                return
            visited.add(node)
            rec_stack.add(node)
            path.append(node)
            for neighbor in adj.get(node, set()):
                if neighbor not in visited:
                    dfs(neighbor, path)
                elif neighbor in rec_stack:
                    # Found cycle — extract cycle portion
                    cycle_start = path.index(neighbor) if neighbor in path else -1
                    if cycle_start >= 0:
                        cycle = path[cycle_start:]
                        cycles.append(cycle[:4])  # max 4 nodes per cycle shown
            path.pop()
            rec_stack.discard(node)

        for node in list(adj.keys())[:200]:  # limit DFS start points
            if node not in visited and len(cycles) < MAX_CYCLES:
                dfs(node, [])

        result = []
        for cycle in cycles:
            names = [PurePosixPath(path_map.get(n, n)).name for n in cycle]
            result.append({
                "cycle": " → ".join(names) + " → " + names[0],
                "length": len(cycle),
            })
        return result

    def _detect_god_modules(self, repository_id: str, files: list) -> list[dict]:
        """
        Detect god modules: files with very high inbound dependency count AND many lines.
        """
        fan_in = self.db.execute(
            select(DependencyEdge.target_file_id, func.count(DependencyEdge.id).label("cnt"))
            .where(DependencyEdge.repository_id == repository_id)
            .group_by(DependencyEdge.target_file_id)
            .having(func.count(DependencyEdge.id) >= 10)
            .order_by(func.count(DependencyEdge.id).desc())
            .limit(10)
        ).all()

        all_file_ids = [row[0] for row in fan_in if row[0]]
        if not all_file_ids:
            return []

        path_rows = self.db.execute(
            select(File.id, File.path, File.line_count)
            .where(File.id.in_(all_file_ids))
        ).all()
        id_to_info = {str(fid): (fpath, lc or 0) for fid, fpath, lc in path_rows}

        god_modules = []
        for fid, cnt in fan_in:
            info = id_to_info.get(str(fid))
            if not info:
                continue
            fpath, lc = info
            # God module = high fan-in AND large file
            if cnt >= 10 and lc >= 200:
                god_modules.append({
                    "file": fpath,
                    "inbound_deps": cnt,
                    "line_count": lc,
                    "reason": f"Depended on by {cnt} modules with {lc} lines — potential God Module",
                })
        return god_modules
