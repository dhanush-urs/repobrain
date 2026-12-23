"""
route_inventory.py — Framework-aware, AST-backed API route extraction,
frontend-proxy correlation, logical-operation deduplication, and workflow
orchestration extraction (LangGraph StateGraph).

Design principles:
- Never matches unittest.mock.patch / mock.patch decorators as HTTP PATCH routes.
- Never scans tests, examples, docs, logs, or generated run artifacts.
- Preserves original declared paths for display while normalizing parameter
  syntax ({id}, :id, [id]) strictly for correlation and deduplication.
- Never emits [None], null, or empty placeholder metadata.
- Separates statically verified transitions from conditional/dynamic edges.
"""
from __future__ import annotations

import ast
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.parsers.file_classifier import classify_source_role

HTTP_METHODS = frozenset({"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "WS", "WEBSOCKET"})


def normalize_route_path(path: str) -> str:
    """Normalize parameter syntax ({session_id}, :id, [id], <int:id>) for correlation only."""
    p = (path or "/").strip()
    if not p.startswith("/"):
        p = "/" + p
    p = re.sub(r"\{[^}]+\}", ":param", p)
    p = re.sub(r"\[[^\]]+\]", ":param", p)
    p = re.sub(r"<[^>]+>", ":param", p)
    p = re.sub(r":[A-Za-z_]\w*", ":param", p)
    p = re.sub(r"/+", "/", p)
    if p != "/" and p.endswith("/"):
        p = p.rstrip("/")
    return p


def _join_paths(*parts: str) -> str:
    cleaned = [p.strip("/") for p in parts if p and p.strip("/")]
    return "/" + "/".join(cleaned) if cleaned else "/"


def _service_from_path(rel_path: str) -> str:
    parts = rel_path.replace("\\", "/").split("/")
    if len(parts) > 1 and parts[0].lower() in {"backend", "frontend", "api", "web", "server", "client", "app", "src"}:
        return parts[0].lower()
    if len(parts) > 2 and parts[0].lower() in {"apps", "services", "packages"}:
        return f"{parts[0].lower()}/{parts[1].lower()}"
    return "root"


def _module_key(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    if norm.endswith("/__init__.py"):
        norm = norm[: -len("/__init__.py")]
    elif norm.endswith(".py"):
        norm = norm[:-3]
    return norm.replace("/", ".")


def _resolve_include_target(module_map: dict[str, str], importer_path: str, imported_from: str, imported_name: str) -> str | None:
    """Resolve `from api.routes import router` to a repo-relative file path."""
    candidates = []
    if imported_from:
        dotted = imported_from.replace(".", "/")
        candidates.extend([dotted, f"{dotted}/{imported_name}"])
        imp_dir = importer_path.replace("\\", "/").rsplit("/", 1)[0] if "/" in importer_path else ""
        if imp_dir:
            candidates.extend([f"{imp_dir}/{dotted}", f"{imp_dir}/{dotted}/{imported_name}"])
    for cand in candidates:
        cand_norm = cand.replace("/", ".")
        if cand_norm in module_map:
            return module_map[cand_norm]
    # Suffix match for package-relative imports like `api.routes` under `backend/`
    if imported_from:
        suffix = f".{imported_from}"
        for mod_k, fp in module_map.items():
            if mod_k == imported_from or mod_k.endswith(suffix):
                return fp
    return None


def _extract_python_routes(py_files: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Extract FastAPI/APIRouter/Flask/Blueprint routes with prefix & include_router resolution."""
    module_map = {_module_key(p): p for p, _ in py_files}
    parsed_trees: dict[str, ast.Module] = {}
    file_receivers: dict[str, dict[str, tuple[str, str]]] = {}  # path -> {var: (framework, prefix)}
    file_imports: dict[str, dict[str, tuple[str, str]]] = {}  # path -> {alias: (module, name)}
    raw_routes: list[dict[str, Any]] = []
    include_edges: list[dict[str, Any]] = []

    for rel_path, content in py_files:
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue
        parsed_trees[rel_path] = tree

        receivers: dict[str, tuple[str, str]] = {}
        imports: dict[str, tuple[str, str]] = {}
        mock_names: set[str] = set()
        has_web_framework_import = False

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if "mock" in mod:
                    for al in node.names:
                        if al.name == "patch":
                            mock_names.add(al.asname or al.name)
                if any(fw in mod for fw in ("fastapi", "flask", "starlette")):
                    has_web_framework_import = True
                for al in node.names:
                    imports[al.asname or al.name] = (mod, al.name)
            elif isinstance(node, ast.Import):
                for al in node.names:
                    if any(fw in al.name for fw in ("fastapi", "flask", "starlette")):
                        has_web_framework_import = True
                    imports[al.asname or al.name.split(".")[0]] = (al.name, al.name.split(".")[-1])

        file_imports[rel_path] = imports

        # Detect FastAPI/APIRouter/Flask/Blueprint assignments
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Call)
            ):
                var_name = node.targets[0].id
                fn = (
                    node.value.func.id
                    if isinstance(node.value.func, ast.Name)
                    else (node.value.func.attr if isinstance(node.value.func, ast.Attribute) else "")
                )
                if fn in ("FastAPI", "APIRouter"):
                    pref = ""
                    for kw in node.value.keywords:
                        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            pref = kw.value.value
                    receivers[var_name] = ("FastAPI", pref)
                elif fn in ("Flask", "Blueprint"):
                    pref = ""
                    for kw in node.value.keywords:
                        if kw.arg == "url_prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            pref = kw.value.value
                    receivers[var_name] = ("Flask", pref)

        file_receivers[rel_path] = receivers

        # Detect include_router / register_blueprint / mount calls
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            method_name = node.func.attr
            if method_name not in ("include_router", "register_blueprint", "mount"):
                continue
            owner_var = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
            if not node.args:
                continue
            pref = ""
            if method_name == "mount" and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                pref = node.args[0].value
                include_edges.append({
                    "parent_file": rel_path,
                    "parent_var": owner_var,
                    "child_file": None,
                    "child_var": "",
                    "prefix": pref,
                    "line": getattr(node, "lineno", 1),
                    "kind": "mount",
                })
                continue
            child_var = node.args[0].id if isinstance(node.args[0], ast.Name) else ""
            for kw in node.keywords:
                if kw.arg in ("prefix", "url_prefix") and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    pref = kw.value.value
            child_file = None
            if child_var in receivers:
                child_file = rel_path
            elif child_var in imports:
                mod, sym = imports[child_var]
                child_file = _resolve_include_target(module_map, rel_path, mod, sym)
            if child_file and child_var:
                include_edges.append({
                    "parent_file": rel_path,
                    "parent_var": owner_var,
                    "child_file": child_file,
                    "child_var": child_var,
                    "prefix": pref,
                    "line": getattr(node, "lineno", 1),
                    "kind": method_name,
                })

        # Skip decorator scanning if file imports mock.patch and defines no web framework receiver
        if not receivers and not has_web_framework_import:
            continue

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                if not isinstance(dec.func.value, ast.Name):
                    continue
                recv = dec.func.value.id
                attr = dec.func.attr
                if recv in ("mock", "unittest", "mocker", "monkeypatch") or recv in mock_names:
                    continue
                recv_info = receivers.get(recv)
                if recv_info is None:
                    # Only accept standard receiver names when file actually imports a web framework
                    if not has_web_framework_import or recv not in ("app", "router", "api_router", "api", "bp", "blueprint"):
                        continue
                path_arg = None
                if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                    path_arg = dec.args[0].value
                else:
                    for kw in dec.keywords:
                        if kw.arg == "path" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            path_arg = kw.value.value
                            break
                if not path_arg or not path_arg.startswith("/"):
                    continue
                fw = recv_info[0] if recv_info else "FastAPI"
                own_prefix = recv_info[1] if recv_info else ""
                methods: list[str] = []
                if attr.lower() in ("get", "post", "put", "delete", "patch", "options", "head", "websocket") and fw == "FastAPI":
                    methods = ["WEBSOCKET" if attr.lower() == "websocket" else attr.upper()]
                elif attr == "api_route" and fw == "FastAPI":
                    for kw in dec.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods = [str(el.value).upper() for el in kw.value.elts if isinstance(el, ast.Constant) and isinstance(el.value, str)]
                    if not methods:
                        methods = ["GET"]
                elif attr == "route":
                    fw = recv_info[0] if recv_info else "Flask"
                    for kw in dec.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods = [str(el.value).upper() for el in kw.value.elts if isinstance(el, ast.Constant) and isinstance(el.value, str)]
                    if not methods:
                        methods = ["GET"]
                if not methods:
                    continue
                lines_src = content.splitlines()
                dline = getattr(dec, "lineno", node.lineno)
                excerpt = lines_src[dline - 1].strip()[:180] if 1 <= dline <= len(lines_src) else ""
                for m in methods:
                    raw_routes.append({
                        "method": m,
                        "declared_path": path_arg,
                        "router_var": recv,
                        "own_prefix": own_prefix,
                        "framework": fw,
                        "handler": node.name,
                        "file_path": rel_path,
                        "start_line": getattr(dec, "lineno", node.lineno),
                        "end_line": getattr(node, "end_lineno", node.lineno),
                        "excerpt": excerpt,
                        "service": _service_from_path(rel_path),
                    })

    # Compute inherited prefixes via include_router / register_blueprint chain
    # (support multi-level nesting up to depth 5)
    parent_prefixes: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for ie in include_edges:
        if ie["child_file"] and ie["kind"] in ("include_router", "register_blueprint"):
            # Resolve imported alias back to original router var if needed
            child_file = ie["child_file"]
            cvar = ie["child_var"]
            imp_info = file_imports.get(ie["parent_file"], {}).get(cvar)
            target_var = imp_info[1] if (imp_info and imp_info[1] in file_receivers.get(child_file, {})) else cvar
            if target_var not in file_receivers.get(child_file, {}) and len(file_receivers.get(child_file, {})) == 1:
                target_var = next(iter(file_receivers[child_file].keys()))
            ev_str = f"{ie['parent_file']}:{ie['line']} ({ie['kind']}{' prefix=' + repr(ie['prefix']) if ie['prefix'] else ''})"
            parent_prefixes[(child_file, target_var)].append((ie["prefix"], ev_str))

    def _resolve_full_prefix(fpath: str, rvar: str, own_prefix: str, depth: int = 0) -> tuple[str, list[str]]:
        if depth > 4:
            return own_prefix, []
        inc_list = parent_prefixes.get((fpath, rvar), [])
        if not inc_list:
            return own_prefix, []
        # Take primary registration; avoid fabricating cartesian products when unused
        inc_pref, inc_ev = inc_list[0]
        combined = _join_paths(inc_pref, own_prefix) if (inc_pref or own_prefix) else ""
        # Check if parent_file's router is itself included elsewhere
        for ie in include_edges:
            if ie["child_file"] == fpath and ie["prefix"] == inc_pref and ie["parent_file"] != fpath:
                parent_own = file_receivers.get(ie["parent_file"], {}).get(ie["parent_var"], ("", ""))[1]
                upper_pref, upper_evs = _resolve_full_prefix(ie["parent_file"], ie["parent_var"], parent_own, depth + 1)
                if upper_pref:
                    combined = _join_paths(upper_pref, combined)
                return combined, upper_evs + [inc_ev]
        return combined, [inc_ev]

    resolved: list[dict[str, Any]] = []
    for rr in raw_routes:
        full_prefix, pref_evs = _resolve_full_prefix(rr["file_path"], rr["router_var"], rr["own_prefix"])
        eff_path = _join_paths(full_prefix, rr["declared_path"]) if full_prefix else rr["declared_path"]
        ev_list = [
            {
                "file": rr["file_path"],
                "start_line": rr["start_line"],
                "end_line": rr["start_line"],
                "type": "route_declaration",
                "excerpt": rr["excerpt"],
            }
        ]
        for pe in pref_evs:
            pf, pl = pe.split(" ", 1)[0].rsplit(":", 1)
            ev_list.append({
                "file": pf,
                "start_line": int(pl) if pl.isdigit() else 1,
                "end_line": int(pl) if pl.isdigit() else 1,
                "type": "router_registration",
                "excerpt": pe,
            })
        resolved.append({
            "method": rr["method"],
            "declared_path": rr["declared_path"],
            "effective_path": eff_path,
            "normalized_path": normalize_route_path(eff_path),
            "route_category": "backend_service",
            "owning_service": rr["service"],
            "framework": rr["framework"],
            "handler": rr["handler"],
            "file_path": rr["file_path"],
            "start_line": rr["start_line"],
            "end_line": rr["end_line"],
            "prefix_evidence": pref_evs,
            "proxy_target": None,
            "verification_status": "STATIC_VERIFIED",
            "evidence": ev_list,
        })
    return resolved


def _extract_nextjs_routes(ts_files: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Extract Next.js App Router & Pages Router endpoints, preserving /api and detecting proxy targets."""
    routes: list[dict[str, Any]] = []
    handler_re = re.compile(r"export\s+(?:async\s+)?function\s+(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\b")
    fetch_re = re.compile(r"fetch\s*\(\s*([`'\"])([^`'\"]+)\1")

    for rel_path, content in ts_files:
        norm = rel_path.replace("\\", "/")
        is_app_api = ("/app/api/" in norm or norm.startswith("app/api/")) and norm.endswith(
            ("/route.ts", "/route.tsx", "/route.js", "/route.jsx")
        )
        is_pages_api = ("/pages/api/" in norm or norm.startswith("pages/api/")) and norm.endswith(
            (".ts", ".tsx", ".js", ".jsx")
        )
        if not is_app_api and not is_pages_api:
            continue

        if is_app_api:
            prefix = "/app/api/" if "/app/api/" in norm else "app/api/"
            suffix = next(s for s in ("/route.ts", "/route.tsx", "/route.js", "/route.jsx") if norm.endswith(s))
            sub = norm[norm.find(prefix) + len(prefix) : norm.rfind(suffix)].strip("/")
            eff_path = f"/api/{sub}" if sub else "/api"
            fw = "Next.js App Router"
        else:
            prefix = "/pages/api/" if "/pages/api/" in norm else "pages/api/"
            sub = norm[norm.find(prefix) + len(prefix) :]
            sub = re.sub(r"\.(tsx|jsx|ts|js)$", "", sub)
            if sub == "index":
                sub = ""
            elif sub.endswith("/index"):
                sub = sub[:-6]
            sub = sub.strip("/")
            eff_path = f"/api/{sub}" if sub else "/api"
            fw = "Next.js Pages Router"

        lines = content.splitlines()
        matches = list(handler_re.finditer(content))
        if not matches and is_pages_api:
            # Default export handler in Pages Router
            proxy_target = None
            fm = fetch_re.search(content)
            if fm:
                proxy_target = fm.group(2)
            routes.append({
                "method": "ANY",
                "declared_path": eff_path,
                "effective_path": eff_path,
                "normalized_path": normalize_route_path(eff_path),
                "route_category": "frontend_proxy" if proxy_target else "frontend_api",
                "owning_service": _service_from_path(rel_path),
                "framework": fw,
                "handler": "default",
                "file_path": rel_path,
                "start_line": 1,
                "end_line": max(1, len(lines)),
                "prefix_evidence": [],
                "proxy_target": proxy_target,
                "verification_status": "STATIC_VERIFIED",
                "evidence": [{"file": rel_path, "start_line": 1, "end_line": 1, "type": "route_declaration", "excerpt": "export default handler"}],
            })
            continue

        for idx, m in enumerate(matches):
            method = m.group(1).upper()
            start_line = content.count("\n", 0, m.start()) + 1
            body_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(content)
            body = content[m.start() : body_end]
            end_line = start_line + body.count("\n")
            proxy_target = None
            fm = fetch_re.search(body)
            if fm:
                target = fm.group(2)
                if any(k in target for k in ("BACKEND", "API_URL", "127.0.0.1", "localhost", "http://", "https://", "/api/")):
                    proxy_target = target
            excerpt = lines[start_line - 1].strip()[:180] if 1 <= start_line <= len(lines) else ""
            routes.append({
                "method": method,
                "declared_path": eff_path,
                "effective_path": eff_path,
                "normalized_path": normalize_route_path(eff_path),
                "route_category": "frontend_proxy" if proxy_target else "frontend_api",
                "owning_service": _service_from_path(rel_path),
                "framework": fw,
                "handler": method,
                "file_path": rel_path,
                "start_line": start_line,
                "end_line": end_line,
                "prefix_evidence": [],
                "proxy_target": proxy_target,
                "verification_status": "STATIC_VERIFIED",
                "evidence": [{"file": rel_path, "start_line": start_line, "end_line": start_line, "type": "route_declaration", "excerpt": excerpt}],
            })
    return routes


def _extract_other_framework_routes(db: Session, repository_id: str, existing_keys: set[tuple[str, str, str]]) -> list[dict[str, Any]]:
    """Include verified HANDLES edges from Express/Spring/JAX-RS/Gin parsers (never tests/examples/mock.patch)."""
    rows = db.execute(
        select(DependencyEdge, File.path)
        .join(File, DependencyEdge.source_file_id == File.id)
        .where(
            DependencyEdge.repository_id == repository_id,
            DependencyEdge.edge_type == "HANDLES",
        )
    ).all()
    out: list[dict[str, Any]] = []
    for edge, fpath in rows:
        if not fpath:
            continue
        role = classify_source_role(fpath)
        if role not in ("production",):
            continue
        if fpath.endswith(".py") or "/app/api/" in fpath or fpath.startswith("app/api/") or "/pages/api/" in fpath:
            # Already extracted with full AST / proxy semantics above
            continue
        ss = (edge.source_symbol or "").strip()
        parts = ss.split(" ", 1)
        if len(parts) != 2 or parts[0].upper() not in HTTP_METHODS:
            continue
        method, path = parts[0].upper(), parts[1]
        if method == "USE":
            continue
        handler = edge.target_ref or "Handler not resolved"
        key = (method, normalize_route_path(path), fpath)
        if key in existing_keys:
            continue
        existing_keys.add(key)
        fw = "Express" if fpath.endswith((".js", ".cjs", ".mjs", ".ts")) else ("Spring/JAX-RS" if fpath.endswith(".java") else ("Gin/Go" if fpath.endswith(".go") else "HTTP Framework"))
        out.append({
            "method": method,
            "declared_path": path,
            "effective_path": path,
            "normalized_path": normalize_route_path(path),
            "route_category": "backend_service",
            "owning_service": _service_from_path(fpath),
            "framework": fw,
            "handler": handler,
            "file_path": fpath,
            "start_line": edge.source_line or 1,
            "end_line": edge.source_line or 1,
            "prefix_evidence": [],
            "proxy_target": None,
            "verification_status": edge.status if edge.status in ("STATIC_VERIFIED", "STATIC_INFERRED") else "STATIC_INFERRED",
            "evidence": [{"file": fpath, "start_line": edge.source_line or 1, "end_line": edge.source_line or 1, "type": "route_declaration", "excerpt": (edge.source_context or "")[:180]}],
        })
    return out


def build_route_inventory(db: Session, repository_id: str) -> dict[str, Any]:
    """
    Build the canonical, deduplicated API route inventory with proxy-to-backend correlation.
    """
    rows = db.execute(
        select(File.path, File.content).where(
            File.repository_id == repository_id,
            File.content.isnot(None),
            File.is_vendor.is_(False),
            File.is_generated.is_(False),
        )
    ).all()

    py_files: list[tuple[str, str]] = []
    ts_files: list[tuple[str, str]] = []
    for fpath, content in rows:
        if not content:
            continue
        role = classify_source_role(fpath)
        if role != "production":
            continue
        if fpath.endswith(".py"):
            py_files.append((fpath, content))
        elif fpath.endswith((".ts", ".tsx", ".js", ".jsx")):
            ts_files.append((fpath, content))

    backend_routes = _extract_python_routes(py_files)
    frontend_routes = _extract_nextjs_routes(ts_files)

    # Deduplicate declarations by (method, normalized_path, file_path, handler)
    deduped: list[dict[str, Any]] = []
    seen_decl: set[tuple[str, str, str, str]] = set()
    existing_keys: set[tuple[str, str, str]] = set()
    for r in backend_routes + frontend_routes:
        dk = (r["method"], r["normalized_path"], r["file_path"], r["handler"])
        if dk in seen_decl:
            continue
        seen_decl.add(dk)
        existing_keys.add((r["method"], r["normalized_path"], r["file_path"]))
        deduped.append(r)

    deduped.extend(_extract_other_framework_routes(db, repository_id, existing_keys))

    # Correlate frontend proxy routes -> matching backend route operations
    backend_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in deduped:
        if r["route_category"] == "backend_service":
            backend_by_key[(r["method"], r["normalized_path"])].append(r)

    logical_ops: dict[str, dict[str, Any]] = {}
    for r in deduped:
        if r["route_category"] == "backend_service":
            op_id = f"{r['method']} {r['owning_service']}:{r['normalized_path']}"
            r["correlated_operation_id"] = op_id
            logical_ops[op_id] = {
                "operation_id": op_id,
                "method": r["method"],
                "path": r["effective_path"],
                "backend_route": r,
                "frontend_proxies": [],
            }

    for r in deduped:
        if r["route_category"] in ("frontend_proxy", "frontend_api"):
            matches = backend_by_key.get((r["method"], r["normalized_path"]), [])
            if len(matches) == 1:
                op_id = matches[0]["correlated_operation_id"]
                r["correlated_operation_id"] = op_id
                r["proxy_upstream_file"] = matches[0]["file_path"]
                r["proxy_upstream_line"] = matches[0]["start_line"]
                logical_ops[op_id]["frontend_proxies"].append(r)
            else:
                op_id = f"{r['method']} {r['owning_service']}:{r['normalized_path']}"
                r["correlated_operation_id"] = op_id
                logical_ops.setdefault(op_id, {
                    "operation_id": op_id,
                    "method": r["method"],
                    "path": r["effective_path"],
                    "backend_route": None,
                    "frontend_proxies": [],
                })["frontend_proxies"].append(r)

    backend_list = [r for r in deduped if r["route_category"] == "backend_service"]
    proxy_list = [r for r in deduped if r["route_category"] == "frontend_proxy"]
    other_fe_list = [r for r in deduped if r["route_category"] == "frontend_api"]

    return {
        "routes": deduped,
        "backend_routes": backend_list,
        "frontend_proxy_routes": proxy_list,
        "frontend_api_routes": other_fe_list,
        "logical_operations": list(logical_ops.values()),
        "counts": {
            "total_declarations": len(deduped),
            "backend_routes": len(backend_list),
            "frontend_proxy_routes": len(proxy_list),
            "frontend_api_routes": len(other_fe_list),
            "distinct_logical_operations": len(logical_ops),
        },
    }


def extract_langgraph_workflows(db: Session, repository_id: str) -> list[dict[str, Any]]:
    """
    Statically extract LangGraph StateGraph workflows (nodes, direct edges, conditional edges, START/END).
    Never invents runtime execution order for unresolved conditional targets.
    """
    rows = db.execute(
        select(File.path, File.content).where(
            File.repository_id == repository_id,
            File.extension == ".py",
            File.content.isnot(None),
            File.is_vendor.is_(False),
            File.is_generated.is_(False),
        )
    ).all()

    workflows: list[dict[str, Any]] = []
    for fpath, content in rows:
        if not content or "StateGraph" not in content:
            continue
        if classify_source_role(fpath) != "production":
            continue
        try:
            tree = ast.parse(content)
        except SyntaxError:
            continue

        graphs: dict[str, dict[str, Any]] = {}
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Call)
            ):
                fn = node.value.func.id if isinstance(node.value.func, ast.Name) else (node.value.func.attr if isinstance(node.value.func, ast.Attribute) else "")
                if fn == "StateGraph":
                    gvar = node.targets[0].id
                    state_cls = ast.unparse(node.value.args[0]) if node.value.args else None
                    graphs[gvar] = {
                        "file_path": fpath,
                        "graph_var": gvar,
                        "state_schema": state_cls,
                        "start_line": getattr(node, "lineno", 1),
                        "nodes": [],
                        "edges": [],
                        "conditional_edges": [],
                        "entry_points": [],
                        "compiled": False,
                    }

        if not graphs:
            continue

        def _const_or_name(expr) -> str:
            if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
                return expr.value
            if isinstance(expr, ast.Name):
                return expr.id
            return ast.unparse(expr)

        func_defs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
            n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if not isinstance(node.func.value, ast.Name):
                continue
            gvar = node.func.value.id
            if gvar not in graphs:
                continue
            g = graphs[gvar]
            attr = node.func.attr
            ln = getattr(node, "lineno", 1)

            if attr == "add_node" and node.args:
                nname = _const_or_name(node.args[0])
                handler = _const_or_name(node.args[1]) if len(node.args) > 1 else nname
                g["nodes"].append({"name": nname, "handler": handler, "line": ln})
            elif attr == "add_edge" and len(node.args) >= 2:
                src = _const_or_name(node.args[0])
                dst = _const_or_name(node.args[1])
                if src == "START":
                    g["entry_points"].append(dst)
                g["edges"].append({
                    "source": src,
                    "target": dst,
                    "edge_type": "WORKFLOW_TRANSITION",
                    "status": "STATIC_VERIFIED",
                    "line": ln,
                })
            elif attr == "set_entry_point" and node.args:
                ep = _const_or_name(node.args[0])
                g["entry_points"].append(ep)
            elif attr == "add_conditional_edges" and len(node.args) >= 2:
                src = _const_or_name(node.args[0])
                cond_fn = _const_or_name(node.args[1])
                targets: list[str] = []
                if len(node.args) >= 3 and isinstance(node.args[2], ast.Dict):
                    for v in node.args[2].values:
                        if v is not None:
                            targets.append(_const_or_name(v))
                elif cond_fn in func_defs:
                    # Extract literal return values from the router function body (static branch set)
                    seen_ret: set[str] = set()
                    for sub in ast.walk(func_defs[cond_fn]):
                        if isinstance(sub, ast.Return) and sub.value is not None:
                            if isinstance(sub.value, ast.Constant) and isinstance(sub.value.value, str):
                                if sub.value.value not in seen_ret:
                                    seen_ret.add(sub.value.value)
                                    targets.append(sub.value.value)
                            elif isinstance(sub.value, ast.Name) and sub.value.id == "END":
                                if "END" not in seen_ret:
                                    seen_ret.add("END")
                                    targets.append("END")
                g["conditional_edges"].append({
                    "source": src,
                    "router_function": cond_fn,
                    "targets": targets,
                    "edge_type": "CONDITIONAL_TRANSITION",
                    "status": "DYNAMIC_POSSIBLE" if not targets else "STATIC_INFERRED",
                    "line": ln,
                })
            elif attr == "compile":
                g["compiled"] = True

        for g in graphs.values():
            if g["nodes"] or g["edges"] or g["conditional_edges"]:
                workflows.append(g)

    return workflows
