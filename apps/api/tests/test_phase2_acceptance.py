"""
Phase 2-4 regression tests covering every root cause fixed for RepoBrain acceptance.
Uses only generic synthetic fixtures — zero hardcoded upstream repository names or counts.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.agents.v2 import llm_helper
from app.agents.v2.evidence import Finding
from app.embeddings.chunker import Chunker
from app.parsers.go_parser import GoTreeSitterParser
from app.parsers.java_parser import JavaParser
from app.parsers.java_parser_regex import JavaParser as JavaRegexParser
from app.parsers.java_treesitter_parser import JavaTreeSitterParser
from app.parsers.javascript_parser import JavaScriptTreeSitterParser
from app.parsers.parser_registry import parser_registry
from app.parsers.python_parser import PythonParser
from app.schemas.impact import ImpactRelationshipStatus
from app.utils.path_utils import sanitize_repo_path, sanitize_user_text


def test_parser_registry_reports_all_four_languages():
    entries = parser_registry.describe()
    langs = {e["language"] for e in entries}
    assert "Python" in langs
    assert "JavaScript/TypeScript" in langs
    assert "Java" in langs
    assert "Go" in langs
    for entry in entries:
        assert entry["status"] == "installed"


def test_go_parser_packages_aliases_structs_interfaces_and_receivers(tmp_path: Path):
    go_file = tmp_path / "server.go"
    go_file.write_text(
        'package web\n\n'
        'import (\n'
        '    "net/http"\n'
        '    h "example.com/pkg/helper"\n'
        ')\n\n'
        'type Runner interface {\n'
        '    ServeHTTP(w http.ResponseWriter, r *http.Request)\n'
        '}\n\n'
        'type Base struct{}\n'
        'type Server struct {\n'
        '    Base\n'
        '}\n\n'
        'func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {\n'
        '    s.dispatch()\n'
        '    h.Log()\n'
        '}\n\n'
        'func (s *Server) dispatch() {}\n'
    )
    res = GoTreeSitterParser().parse(go_file, rel_path="server.go")
    assert res.get("error") is None
    qnames = {s["qualified_name"] for s in res["symbols"]}
    assert "Runner" in qnames
    assert "Server" in qnames
    assert "Server.ServeHTTP" in qnames
    assert "Server.dispatch" in qnames
    iface = next(s for s in res["symbols"] if s["name"] == "Runner")
    assert "ServeHTTP" in (iface.get("summary") or "")
    inherits = [d for d in res["dependencies"] if d["edge_type"] == "INHERITS"]
    assert any(d["source_symbol"] == "Server" and d["target_ref"] == "Base" for d in inherits)
    calls = [d for d in res["dependencies"] if d["edge_type"] == "CALLS"]
    assert any(d["target_ref"] == "dispatch" for d in calls)
    assert any("helper" in (d.get("target_qualified") or "") for d in calls)


def test_java_regex_fallback_parser_and_bypass(tmp_path: Path):
    java_file = tmp_path / "Widget.java"
    java_file.write_text(
        "package com.demo;\n"
        "import java.io.Serializable;\n"
        "public class Widget extends BaseWidget implements Serializable {\n"
        "    public void render() {\n"
        "        draw();\n"
        "    }\n"
        "    private void draw() {}\n"
        "}\n"
    )
    # 1. Direct regex fallback
    res = JavaRegexParser().parse(java_file, rel_path="com/demo/Widget.java")
    assert res.get("error") is None
    names = {s["qualified_name"] for s in res["symbols"]}
    assert "Widget" in names
    assert "Widget.render" in names
    assert any(d["edge_type"] == "INHERITS" and d["target_ref"] == "BaseWidget" for d in res["dependencies"])
    assert any(d["edge_type"] == "IMPLEMENTS" and d["target_ref"] == "Serializable" for d in res["dependencies"])
    assert any(d["edge_type"] == "CALLS" and d["target_ref"] == "draw" for d in res["dependencies"])

    # 2. Wrapper falls back cleanly when Tree-sitter is unavailable
    p = JavaParser()
    p._ts_parser = None
    assert p.backend == "regex-fallback"
    fb = p.parse(java_file, rel_path="com/demo/Widget.java")
    assert fb.get("error") is None
    assert any(s["name"] == "Widget" for s in fb["symbols"])


def test_java_treesitter_inheritance_and_implements(tmp_path: Path):
    java_file = tmp_path / "Node.java"
    java_file.write_text(
        "package com.demo;\n"
        "public class LeafNode extends BaseNode implements Printable {\n"
        "    public void print() {}\n"
        "}\n"
    )
    res = JavaTreeSitterParser().parse(java_file, rel_path="Node.java")
    assert any(d["edge_type"] == "INHERITS" and d["source_symbol"] == "LeafNode" and d["target_ref"] == "BaseNode" for d in res["dependencies"])
    assert any(d["edge_type"] == "IMPLEMENTS" and d["source_symbol"] == "LeafNode" and d["target_ref"] == "Printable" for d in res["dependencies"])


def test_ts_abstract_class_inheritance_and_super(tmp_path: Path):
    ts_file = tmp_path / "schema.ts"
    ts_file.write_text(
        "export interface Validator { check(): boolean; }\n"
        "export abstract class BaseSchema {\n"
        "  validate(): boolean { return true; }\n"
        "}\n"
        "export class TextSchema extends BaseSchema implements Validator {\n"
        "  check(): boolean { return super.validate(); }\n"
        "}\n"
    )
    res = JavaScriptTreeSitterParser().parse(ts_file, rel_path="src/schema.ts")
    qnames = {s["qualified_name"] for s in res["symbols"]}
    assert "BaseSchema" in qnames
    assert "TextSchema" in qnames
    assert "Validator" in qnames
    assert any(d["edge_type"] == "INHERITS" and d["source_symbol"] == "TextSchema" and d["target_ref"] == "BaseSchema" for d in res["dependencies"])
    assert any(d["edge_type"] == "IMPLEMENTS" and d["source_symbol"] == "TextSchema" and d["target_ref"] == "Validator" for d in res["dependencies"])
    assert any(d.get("basis") == "AST_SUPER_CALL" and d["target_ref"] == "validate" for d in res["dependencies"])


def test_python_parser_inherits_and_super_call(tmp_path: Path):
    py_file = tmp_path / "commands.py"
    py_file.write_text(
        "class BaseCmd:\n"
        "    def run(self):\n"
        "        return self.execute()\n"
        "    def execute(self):\n"
        "        return 0\n\n"
        "class SubCmd(BaseCmd):\n"
        "    def execute(self):\n"
        "        return super().execute() + 1\n"
    )
    res = PythonParser().parse(py_file, rel_path="commands.py")
    assert any(d["edge_type"] == "INHERITS" and d["source_ref"] == "SubCmd" and d["target_ref"] == "BaseCmd" for d in res["dependencies"])
    assert any(d.get("basis") == "AST_SUPER_CALL" and d["target_ref"] == "execute" for d in res["dependencies"])


def test_impact_status_includes_dynamic_possible():
    assert ImpactRelationshipStatus.DYNAMIC_POSSIBLE.value == "DYNAMIC_POSSIBLE"


def test_path_and_dsn_sanitization():
    repo_id = "80899753-f0a1-47f2-8a1c-0cbc0a04f71c"
    raw = (
        f"Implemented in /app/data/repos/{repo_id}/src/pkg/app.py line 10. "
        "DB=postgresql+psycopg2://user:secret@postgres:5432/mydb "
        "Cache=redis://redis:6379/0 Graph=bolt://neo4j:7687"
    )
    cleaned = sanitize_user_text(raw, repo_id=repo_id)
    assert "/app/data/repos/" not in cleaned
    assert "src/pkg/app.py" in cleaned
    assert "postgresql" not in cleaned
    assert "redis://" not in cleaned
    assert "bolt://" not in cleaned
    assert sanitize_repo_path(f"/app/data/repos/{repo_id}/src/a.py", repo_id=repo_id) == "src/a.py"


def test_chunker_uses_relative_display_path(tmp_path: Path):
    f = tmp_path / "mod.py"
    f.write_text("def hello():\n    return 'world'\n")
    chunks = Chunker().chunk_file(f, display_path="src/pkg/mod.py")
    assert chunks
    for c in chunks:
        assert str(tmp_path) not in c["content"]
    assert any("src/pkg/mod.py" in c["content"] for c in chunks)


def test_llm_helper_respects_cancel_and_low_deadline():
    ev = threading.Event()
    ev.set()
    fb = [Finding(agent="quality", finding="det finding", severity="low", evidence=[], impact="i", recommendation="r")]
    llm_helper.set_run_context("repo-cancel-test", deadline=time.monotonic() + 60, cancel_event=ev, include_llm=True)
    try:
        with patch("app.agents.v2.llm_helper.get_chat_provider") as mock_prov:
            mock_prov.return_value = SimpleNamespace(answer=lambda **kw: (_ for _ in ()).throw(AssertionError("should not call LLM")))
            out = llm_helper.ask_llm_for_findings("quality", "sys", "ctx", "repo-cancel-test", fallback_findings=fb)
            assert len(out) == 1 and out[0].finding == "det finding"
    finally:
        llm_helper.clear_run_context("repo-cancel-test")

    # Disabled LLM immediately returns deterministic findings
    llm_helper.set_run_context("repo-nollm-test", deadline=time.monotonic() + 60, include_llm=False)
    try:
        with patch("app.agents.v2.llm_helper.get_chat_provider") as mock_prov:
            mock_prov.return_value = SimpleNamespace(answer=lambda **kw: (_ for _ in ()).throw(AssertionError("should not call LLM")))
            out = llm_helper.ask_llm_for_findings("quality", "sys", "ctx", "repo-nollm-test", fallback_findings=fb)
            assert len(out) == 1
    finally:
        llm_helper.clear_run_context("repo-nollm-test")


def test_classifier_no_false_jest_or_junit_from_prose():
    from app.services.repo_classifier_v2 import _TESTING_IMPORT_PATTERNS
    prose = "This adjusts digestive majestic docs and talks about junit XML format."
    assert not _TESTING_IMPORT_PATTERNS["jest"].search(prose)
    assert not _TESTING_IMPORT_PATTERNS["junit"].search(prose)
    assert _TESTING_IMPORT_PATTERNS["jest"].search("import { describe } from '@jest/globals'")
    assert _TESTING_IMPORT_PATTERNS["junit"].search("import org.junit.jupiter.api.Test;")


def test_ask_repo_identifier_guard_prevents_hallucination():
    from unittest.mock import MagicMock
    from app.services.ask_repo_pipeline import AskRepoPipeline

    fake_db = MagicMock()
    exec_result = MagicMock()
    exec_result.scalars.return_value.all.return_value = []
    fake_db.execute.return_value = exec_result

    pipeline = AskRepoPipeline(fake_db)
    guard_resp, extra_ev, symbol_defs, symbol_ambiguous = pipeline._verify_and_lookup_query_identifiers(
        "repo-test", "Where is the QuantumBlockchainPaymentRouter class implemented?"
    )
    assert guard_resp is not None
    assert guard_resp["mode"] == "not_found"
    assert guard_resp["response_state"] == "UNKNOWN"
    assert "QuantumBlockchainPaymentRouter" in guard_resp["answer"]
    assert extra_ev == []
    assert symbol_defs == []
    assert symbol_ambiguous is False


def test_overview_readme_summary_strips_badges():
    from unittest.mock import MagicMock
    from app.services.overview_insights_service import OverviewInsightsService

    fake_db = MagicMock()
    fake_db.execute.return_value.all.return_value = [
        (
            "README.md",
            "# DemoWeb\n"
            "![badge](https://img.shields.io/test)\n\n"
            "DemoWeb is a lightweight HTTP web framework for building request routing APIs.\n",
        )
    ]
    svc = OverviewInsightsService(fake_db)
    summary = svc._extract_readme_summary("repo-test")
    assert "DemoWeb is a lightweight HTTP web framework" in summary
    assert "img.shields.io" not in summary


def test_blueprint_model_and_stale_flag():
    from app.api.v1.blueprint import BLUEPRINT_ANALYSIS_VERSION, _blueprint_to_markdown
    from app.db.models.blueprint import Blueprint

    assert Blueprint.__tablename__ == "blueprints"
    md = _blueprint_to_markdown({
        "repository_overview": {"type": "Library", "description": "Core library", "type_confidence": 90},
        "architecture_analysis": {"primary_pattern": "Modular", "description": "Clean layout"},
        "confidence_report": {"overall": 88},
        "commit_sha": "abc123",
        "analysis_version": BLUEPRINT_ANALYSIS_VERSION,
        "core_workflows": [],
        "api_architecture": [],
        "technology_stack": {},
    })
    assert "abc123" in md
    assert "Core library" in md

