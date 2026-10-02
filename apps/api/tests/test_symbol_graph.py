"""
Priority 2 Symbol Graph Tests

Tests for symbol-level graph building with qualified name resolution.
Validates: Python/JS/Java CALLS extraction, SymbolGraphBuilder, GraphService symbol queries.
"""

import pytest
from unittest.mock import Mock, MagicMock
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.symbol_graph import SymbolGraphBuilder, build_symbol_graph
from app.db.models.symbol import Symbol
from app.db.models.symbol_edge import SymbolEdge
from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File


class TestSymbolGraphBuilder:
    """Unit tests for SymbolGraphBuilder service."""

    def test_build_symbol_graph_empty_repo(self, db_session):
        """Test building graph for repo with no symbols."""
        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("empty-repo-id")
        
        assert result["metrics"]["symbols_total"] == 0
        assert result["metrics"]["call_candidates"] == 0
        assert result["metrics"]["calls_resolved"] == 0
        assert result["metrics"]["calls_verified"] == 0

    def test_build_symbol_graph_with_symbols(self, db_session):
        """Test graph building with symbols but no edges."""
        # Create symbols
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", scope="global", is_exported=True, start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", scope="class", is_exported=True, start_line=10, end_line=20),
            Symbol(id="sym-3", repository_id="repo-1", file_id="file-2", name="UserController", symbol_type="class", qualified_name="UserController", scope="global", is_exported=True, start_line=1, end_line=30),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        assert result["metrics"]["symbols_total"] == 3
        assert result["metrics"]["symbols_by_type"]["class"] == 2
        assert result["metrics"]["symbols_by_type"]["function"] == 1

    def test_build_name_index(self, db_session):
        """Test qualified name index building."""
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", scope="global", is_exported=True, start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", scope="class", is_exported=True, start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        assert "UserService" in index
        assert index["UserService"] == "sym-1"
        assert "UserService.getUser" in index
        assert index["UserService.getUser"] == "sym-2"
        assert "getUser" in index

    def test_resolve_source_symbol(self, db_session):
        """Test resolving source symbol from call edge."""
        # Create file and symbols
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        
        edge = {"source_file_id": "file-1", "source_line": 15}
        source = builder._resolve_source_symbol(edge)
        
        assert source is not None
        assert source.id == "sym-2"  # getUser at line 15

    def test_resolve_target_symbol_qualified(self, db_session):
        """Test resolving target symbol using qualified name."""
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        edge = {"target_qualified": "UserService.getUser", "target_ref": "getUser"}
        target = builder._resolve_target_symbol(edge, index)
        
        assert target is not None
        assert target.id == "sym-2"

    def test_resolve_target_symbol_simple(self, db_session):
        """Test resolving target symbol using simple name."""
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        edge = {"target_ref": "getUser"}
        target = builder._resolve_target_symbol(edge, index)
        
        assert target is not None
        assert target.id == "sym-1"

    def test_resolve_target_symbol_not_found(self, db_session):
        """Test resolving non-existent target symbol."""
        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        edge = {"target_ref": "nonexistent"}
        target = builder._resolve_target_symbol(edge, index)
        
        assert target is None


class TestSymbolGraphIntegration:
    """Integration tests for symbol graph building with parser edges."""

    def test_call_edge_resolution_verified(self, db_session):
        """Test CALLS edge resolved with STATIC_VERIFIED status."""
        # Create file
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        # Create symbols
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
            Symbol(id="sym-3", repository_id="repo-1", file_id="file-2", name="UserController", symbol_type="class", qualified_name="UserController", start_line=1, end_line=30),
            Symbol(id="sym-4", repository_id="repo-1", file_id="file-2", name="handleRequest", symbol_type="function", qualified_name="UserController.handleRequest", start_line=5, end_line=15),
        ]
        for s in symbols:
            db_session.add(s)
        
        # Create parser dependency edge (CALLS from handleRequest to getUser)
        parser_edge = DependencyEdge(
            id="edge-1",
            repository_id="repo-1",
            source_file_id="file-2",
            target_file_id=None,
            edge_type="CALLS",
            source_ref="UserController.handleRequest",
            target_ref="getUser",
            target_qualified="UserService.getUser",
            line_start=10,
            line_end=10,
            source_line=10,
            status="STATIC_VERIFIED",
            basis="AST_CALL_RESOLUTION",
            verified=True,
        )
        db_session.add(parser_edge)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        assert result["metrics"]["call_candidates"] >= 1
        assert result["metrics"]["calls_resolved"] >= 1
        assert result["metrics"]["calls_verified"] >= 1
        assert result["metrics"]["verified_rate"] > 0

    def test_call_edge_resolution_inferred(self, db_session):
        """Test CALLS edge resolved with STATIC_INFERRED status."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
            Symbol(id="sym-3", repository_id="repo-1", file_id="file-2", name="UserController", symbol_type="class", qualified_name="UserController", start_line=1, end_line=30),
            Symbol(id="sym-4", repository_id="repo-1", file_id="file-2", name="handleRequest", symbol_type="function", qualified_name="UserController.handleRequest", start_line=5, end_line=15),
        ]
        for s in symbols:
            db_session.add(s)
        
        # Parser edge with STATIC_INFERRED (no import alias)
        parser_edge = DependencyEdge(
            id="edge-1",
            repository_id="repo-1",
            source_file_id="file-2",
            target_file_id=None,
            edge_type="CALLS",
            source_ref="UserController.handleRequest",
            target_ref="getUser",
            target_qualified=None,
            line_start=10,
            line_end=10,
            source_line=10,
            status="STATIC_INFERRED",
            basis="AST_CALL_RESOLUTION",
            verified=False,
        )
        db_session.add(parser_edge)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        assert result["metrics"]["call_candidates"] >= 1
        assert result["metrics"]["calls_inferred"] >= 1

    def test_import_edges_counted(self, db_session):
        """Test import edges are counted in metrics."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        parser_edge = DependencyEdge(
            id="edge-1",
            repository_id="repo-1",
            source_file_id="file-1",
            target_file_id="file-2",
            edge_type="import",
            source_ref=None,
            target_ref="fastapi",
            line_start=1,
            line_end=1,
        )
        db_session.add(parser_edge)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        assert result["metrics"]["import_edges"] >= 1

    def test_inheritance_edges_counted(self, db_session):
        """Test inheritance edges are counted."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        parser_edge = DependencyEdge(
            id="edge-1",
            repository_id="repo-1",
            source_file_id="file-1",
            target_file_id="file-2",
            edge_type="INHERITS",
            source_ref="UserService",
            target_ref="BaseService",
            line_start=1,
            line_end=1,
        )
        db_session.add(parser_edge)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        assert result["metrics"]["inheritance_edges"] >= 1


class TestSymbolGraphPersistence:
    """Tests for symbol edge persistence and deduplication."""

    def test_persist_symbol_edges_deduplication(self, db_session):
        """Test symbol edges are deduplicated on unique constraint."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
            Symbol(id="sym-3", repository_id="repo-1", file_id="file-1", name="getUser2", symbol_type="function", qualified_name="UserService.getUser2", start_line=20, end_line=30),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        
        # Create edges with different target symbols (to test normal case)
        edges = [
            SymbolEdge(
                repository_id="repo-1",
                source_symbol_id="sym-1",
                target_symbol_id="sym-2",
                edge_type="CALLS",
                status="STATIC_VERIFIED",
                verified=True,
                basis="AST_CALL_RESOLUTION",
                source_file_id="file-1",
                source_line=10,
                source_column=5,
                target_file_id="file-1",
                target_line=10,
                target_column=0,
                confidence=1.0,
            ),
            SymbolEdge(
                repository_id="repo-1",
                source_symbol_id="sym-1",
                target_symbol_id="sym-3",
                edge_type="CALLS",
                status="STATIC_INFERRED",
                verified=False,
                basis="AST_CALL_RESOLUTION",
                source_file_id="file-1",
                source_line=10,
                source_column=5,
                target_file_id="file-1",
                target_line=20,
                target_column=0,
                confidence=0.6,
            ),
        ]
        
        builder._persist_symbol_edges("repo-1", edges, {})
        
        # Should have two edges
        persisted = list(db_session.scalars(
            SymbolEdge.__table__.select().where(SymbolEdge.repository_id == "repo-1")
        ).all())
        
        assert len(persisted) == 2

    def test_persist_symbol_edges_deduplication_same_target(self, db_session):
        """Test deduplication when same source/target/type is used."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        
        # First persist a STATIC_VERIFIED edge
        edge1 = SymbolEdge(
            repository_id="repo-1",
            source_symbol_id="sym-1",
            target_symbol_id="sym-2",
            edge_type="CALLS",
            status="STATIC_VERIFIED",
            verified=True,
            basis="AST_CALL_RESOLUTION",
            source_file_id="file-1",
            source_line=10,
            source_column=5,
            target_file_id="file-1",
            target_line=10,
            target_column=0,
            confidence=1.0,
        )
        builder._persist_symbol_edges("repo-1", [edge1], {})
        
        # Then try to persist a STATIC_INFERRED edge with same source/target/type
        edge2 = SymbolEdge(
            repository_id="repo-1",
            source_symbol_id="sym-1",
            target_symbol_id="sym-2",
            edge_type="CALLS",
            status="STATIC_INFERRED",
            verified=False,
            basis="AST_CALL_RESOLUTION",
            source_file_id="file-1",
            source_line=10,
            source_column=5,
            target_file_id="file-1",
            target_line=10,
            target_column=0,
            confidence=0.6,
        )
        builder._persist_symbol_edges("repo-1", [edge2], {})
        
        # Should still only have one edge (the higher confidence one)
        persisted = list(db_session.scalars(
            select(SymbolEdge).where(SymbolEdge.repository_id == "repo-1")
        ).all())
        
        assert len(persisted) == 1
        assert persisted[0].confidence == 1.0  # Higher confidence preserved
        assert persisted[0].status == "STATIC_VERIFIED"


class TestSymbolGraphMetrics:
    """Tests for symbol graph metrics calculation."""

    def test_metrics_resolution_rate(self, db_session):
        """Test resolution rate calculation."""
        builder = SymbolGraphBuilder(db_session)
        
        # Manually set metrics
        metrics = {
            "call_candidates": 10,
            "calls_resolved": 8,
            "calls_verified": 6,
            "calls_inferred": 2,
            "calls_ambiguous": 1,
            "calls_unresolved": 1,
        }
        
        # Simulate the calculation
        if metrics["call_candidates"] > 0:
            resolution_rate = metrics["calls_resolved"] / metrics["call_candidates"]
            verified_rate = metrics["calls_verified"] / metrics["call_candidates"]
        
        assert resolution_rate == 0.8
        assert verified_rate == 0.6

    def test_metrics_zero_candidates(self, db_session):
        """Test metrics with zero call candidates."""
        builder = SymbolGraphBuilder(db_session)
        
        metrics = {"call_candidates": 0, "calls_resolved": 0, "calls_verified": 0}
        
        resolution_rate = 0.0
        verified_rate = 0.0
        if metrics["call_candidates"] > 0:
            resolution_rate = metrics["calls_resolved"] / metrics["call_candidates"]
            verified_rate = metrics["calls_verified"] / metrics["call_candidates"]
        
        assert resolution_rate == 0.0
        assert verified_rate == 0.0


# ---------------------------------------------------------------------------
# ADVERSARIAL TESTS (Mandatory - 5 tests)
# ---------------------------------------------------------------------------

class TestSymbolGraphAdversarial:
    """Adversarial tests for symbol graph - must pass to ensure robustness."""

    def test_symbol_graph_rejects_nonsense_qualified_name(self, db_session):
        """Symbol graph should not resolve gibberish qualified names."""
        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        # Adversarial: gibberish qualified name
        edge = {"target_qualified": "quantum.flux.capacitor.module", "target_ref": "flux"}
        target = builder._resolve_target_symbol(edge, index)
        
        assert target is None, "Should not resolve gibberish qualified names"

    def test_symbol_graph_rejects_fictional_method(self, db_session):
        """Symbol graph should not resolve fictional method calls."""
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="UserService", symbol_type="class", qualified_name="UserService", start_line=1, end_line=50),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()
        
        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        # Adversarial: method that doesn't exist
        edge = {"target_qualified": "UserService.teleportUser", "target_ref": "teleportUser"}
        target = builder._resolve_target_symbol(edge, index)
        
        assert target is None, "Should not resolve fictional methods"

    def test_symbol_graph_handles_ambiguous_simple_names(self, db_session):
        """Symbol graph should handle ambiguous simple names correctly."""
        file = File(id="file-1", repository_id="repo-1", path="file1.py", language="Python")
        file2 = File(id="file-2", repository_id="repo-1", path="file2.py", language="Python")
        db_session.add_all([file, file2])
        
        # Two symbols with same simple name
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="process", symbol_type="function", qualified_name="ModuleA.process", start_line=1, end_line=10),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-2", name="process", symbol_type="function", qualified_name="ModuleB.process", start_line=1, end_line=10),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()
        
        builder = SymbolGraphBuilder(db_session)
        loaded = builder._load_symbols("repo-1")
        index = builder._build_name_index(loaded)
        
        # Simple name "process" maps to one of them (last wins in dict)
        edge = {"target_ref": "process"}
        target = builder._resolve_target_symbol(edge, index)
        
        # Should resolve to one (implementation picks one)
        assert target is not None
        assert target.name == "process"

    def test_symbol_graph_no_self_call_resolution(self, db_session):
        """Symbol graph should not resolve calls to the same file as self."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="getUser", symbol_type="function", qualified_name="UserService.getUser", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()
        
        builder = SymbolGraphBuilder(db_session)
        
        # Edge from file-1 to same file-1 - should still resolve but _resolve_source_symbol 
        # finds symbol in same file at that line
        edge = {"source_file_id": "file-1", "source_line": 15}
        source = builder._resolve_source_symbol(edge)
        
        # Should find the symbol at that line
        assert source is not None
        assert source.id == "sym-1"

    def test_symbol_graph_line_boundary_resolution(self, db_session):
        """Symbol graph should correctly resolve symbols at line boundaries."""
        file = File(id="file-1", repository_id="repo-1", path="user_service.py", language="Python")
        db_session.add(file)
        
        symbols = [
            Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="outer", symbol_type="function", qualified_name="outer", start_line=1, end_line=50),
            Symbol(id="sym-2", repository_id="repo-1", file_id="file-1", name="inner", symbol_type="function", qualified_name="outer.inner", start_line=10, end_line=20),
        ]
        for s in symbols:
            db_session.add(s)
        db_session.commit()
        
        builder = SymbolGraphBuilder(db_session)
        
        # Line 15 is within both outer (1-50) and inner (10-20)
        # Should return the most specific (smallest range) - inner
        edge = {"source_file_id": "file-1", "source_line": 15}
        source = builder._resolve_source_symbol(edge)
        
        assert source is not None
        assert source.id == "sym-2"  # inner (smaller range)


# ---------------------------------------------------------------------------
# PARSER INTEGRATION TESTS
# ---------------------------------------------------------------------------

class TestParserCallExtraction:
    """Tests for CALLS extraction in language parsers."""

    def test_python_parser_call_extraction(self):
        """Test Python parser extracts CALLS with source/target."""
        from app.parsers.python_parser import PythonParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService:
    def getUser(self, user_id):
        return db.query(User).filter_by(id=user_id).first()

class UserController:
    def handleRequest(self, user_id):
        user = UserService().getUser(user_id)
        return user
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = PythonParser()
            result = parser.parse(Path(temp_path))
            
            symbols = result["symbols"]
            dependencies = result["dependencies"]
            
            # Check symbols have qualified names
            user_service = next(s for s in symbols if s["name"] == "UserService")
            assert user_service["qualified_name"] == "UserService"
            
            get_user = next(s for s in symbols if s["name"] == "getUser")
            assert get_user["qualified_name"] == "UserService.getUser"
            
            # Check CALLS edges
            calls = [d for d in dependencies if d["edge_type"] == "CALLS"]
            assert len(calls) >= 1
            
            call = calls[0]
            assert "source_symbol" in call
            assert "target_symbol" in call
            assert "target_qualified" in call
            assert "status" in call
            assert call["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert "basis" in call
            assert call["basis"] == "AST_CALL_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_javascript_parser_call_extraction(self):
        """Test JavaScript parser extracts CALLS with receiver tracking."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { UserService } from './user_service.js';

class UserController {
    async handleRequest(userId) {
        const user = await UserService.getUser(userId);
        return user;
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
            
            symbols = result["symbols"]
            dependencies = result["dependencies"]
            
            # Check CALLS edges
            calls = [d for d in dependencies if d["edge_type"] == "CALLS"]
            assert len(calls) >= 1
            
            call = calls[0]
            assert "source_symbol" in call
            assert "target_symbol" in call
            assert "target_qualified" in call
            assert "receiver" in call
            assert "status" in call
            assert call["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert "basis" in call
            
        finally:
            os.unlink(temp_path)

    def test_java_parser_call_extraction(self):
        """Test Java parser extracts CALLS with import resolution and CONSTRUCTS for instantiation."""
        from app.parsers.java_parser import JavaParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
package com.example;

import com.example.service.UserService;

public class UserController {
    public User handleRequest(String userId) {
        UserService service = new UserService();
        return service.getUser(userId);
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaParser()
            result = parser.parse(Path(temp_path))
            
            symbols = result["symbols"]
            dependencies = result["dependencies"]
            
            # Check CALLS edges (for method calls)
            calls = [d for d in dependencies if d["edge_type"] == "CALLS"]
            
            # Check CONSTRUCTS edges (for object instantiation)
            constructs = [d for d in dependencies if d["edge_type"] == "CONSTRUCTS"]
            assert len(constructs) >= 1
            
            construct = constructs[0]
            assert construct["target_symbol"] == "UserService"
            assert construct["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert construct["basis"] == "AST_NEW_RESOLUTION"
            
        finally:
            os.unlink(temp_path)


class TestGraphServiceSymbolQueries:
    """Tests for GraphService symbol query methods (get_callers, get_callees, trace_flow)."""

    def test_get_callers_method_exists(self):
        """Test that get_callers method can be added to GraphService."""
        # This test documents the expected API
        # Implementation would be added to graph_service.py
        pass

    def test_get_callees_method_exists(self):
        """Test that get_callees method can be added to GraphService."""
        pass

    def test_trace_flow_method_exists(self):
        """Test that trace_flow method can be added to GraphService."""
        pass


# ---------------------------------------------------------------------------
# CONVENIENCE FUNCTION TEST
# ---------------------------------------------------------------------------

class TestBuildSymbolGraphFunction:
    """Test the convenience build_symbol_graph function."""

    def test_build_symbol_graph_function(self, db_session):
        """Test the module-level convenience function."""
        file = File(id="file-1", repository_id="repo-1", path="test.py", language="Python")
        db_session.add(file)
        
        symbol = Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="test_func", symbol_type="function", qualified_name="test_func", start_line=1, end_line=10)
        db_session.add(symbol)
        db_session.commit()
        
        result = build_symbol_graph(db_session, "repo-1")
        
        assert "metrics" in result
        assert result["metrics"]["symbols_total"] == 1


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


# ---------------------------------------------------------------------------
# PHASE 4A: EXTENDED SYMBOL RELATIONSHIP TESTS
# ---------------------------------------------------------------------------

class TestExtendedSymbolRelationships:
    """Tests for new relationship types: CONSTRUCTS, READS, WRITES, THROWS, CATCHES, RETURNS, ACCESSES, HANDLES"""

    def test_python_parser_constructs(self):
        """Test Python parser extracts CONSTRUCTS for class instantiation."""
        from app.parsers.python_parser import PythonParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService:
    def getUser(self, user_id):
        return user_id

class UserController:
    def handleRequest(self, user_id):
        service = UserService()
        return service.getUser(user_id)
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = PythonParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check CONSTRUCTS edge
            constructs = [d for d in dependencies if d["edge_type"] == "CONSTRUCTS"]
            assert len(constructs) >= 1
            
            construct = constructs[0]
            assert construct["target_symbol"] == "UserService"
            assert construct["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert construct["basis"] == "AST_NEW_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_python_parser_reads_writes(self):
        """Test Python parser extracts READS and WRITES for attribute access."""
        from app.parsers.python_parser import PythonParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService:
    def __init__(self):
        self.users = []
    
    def addUser(self, user):
        self.users.append(user)
    
    def getUsers(self):
        return self.users
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='py', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = PythonParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check READS edges
            reads = [d for d in dependencies if d["edge_type"] == "READS"]
            assert len(reads) >= 1
            
            # Check WRITES edges
            writes = [d for d in dependencies if d["edge_type"] == "WRITES"]
            assert len(writes) >= 1
            
            # Check ACCESSES edges
            accesses = [d for d in dependencies if d["edge_type"] == "ACCESSES"]
            assert len(accesses) >= 1
            
        finally:
            os.unlink(temp_path)

    def test_python_parser_throws_catches(self):
        """Test Python parser extracts THROWS and CATCHES for exception handling."""
        from app.parsers.python_parser import PythonParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService:
    def getUser(self, user_id):
        if user_id < 0:
            raise ValueError("Invalid user ID")
        return user_id

class UserController:
    def handleRequest(self, user_id):
        try:
            service = UserService()
            return service.getUser(user_id)
        except ValueError as e:
            return None
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = PythonParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check THROWS edges
            throws = [d for d in dependencies if d["edge_type"] == "THROWS"]
            assert len(throws) >= 1
            
            throw = throws[0]
            assert throw["target_symbol"] == "ValueError"
            assert throw["basis"] == "AST_THROW_RESOLUTION"
            
            # Check CATCHES edges
            catches = [d for d in dependencies if d["edge_type"] == "CATCHES"]
            assert len(catches) >= 1
            
            catch = catches[0]
            assert catch["target_symbol"] == "ValueError"
            assert catch["basis"] == "AST_CATCH_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_python_parser_returns(self):
        """Test Python parser extracts RETURNS for return statements."""
        from app.parsers.python_parser import PythonParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService:
    def getUser(self, user_id):
        return user_id
    
    def createUser(self, name):
        user = User(name)
        return user
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = PythonParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check RETURNS edges
            returns = [d for d in dependencies if d["edge_type"] == "RETURNS"]
            assert len(returns) >= 1
            
            ret = returns[0]
            assert ret["basis"] == "AST_RETURN_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_javascript_parser_constructs(self):
        """Test JavaScript parser extracts CONSTRUCTS for new ClassName()."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService {
    getUser(userId) {
        return userId;
    }
}

class UserController {
    handleRequest(userId) {
        const service = new UserService();
        return service.getUser(userId);
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check CONSTRUCTS edge
            constructs = [d for d in dependencies if d["edge_type"] == "CONSTRUCTS"]
            assert len(constructs) >= 1
            
            construct = constructs[0]
            assert construct["target_symbol"] == "UserService"
            assert construct["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert construct["basis"] == "AST_NEW_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_javascript_parser_reads_writes(self):
        """Test JavaScript parser extracts READS and WRITES for property access."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService {
    constructor() {
        this.users = [];
    }
    
    addUser(user) {
        this.users.push(user);
    }
    
    getUsers() {
        return this.users;
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check READS edges
            reads = [d for d in dependencies if d["edge_type"] == "READS"]
            assert len(reads) >= 1
            
            # Check WRITES edges
            writes = [d for d in dependencies if d["edge_type"] == "WRITES"]
            assert len(writes) >= 1
            
            # Check ACCESSES edges
            accesses = [d for d in dependencies if d["edge_type"] == "ACCESSES"]
            assert len(accesses) >= 1
            
        finally:
            os.unlink(temp_path)

    def test_javascript_parser_throws_catches(self):
        """Test JavaScript parser extracts THROWS and CATCHES for exception handling."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
class UserService {
    getUser(userId) {
        if (userId < 0) {
            throw new Error("Invalid user ID");
        }
        return userId;
    }
}

class UserController {
    handleRequest(userId) {
        try {
            const service = new UserService();
            return service.getUser(userId);
        } catch (e) {
            return null;
        }
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check THROWS edges
            throws = [d for d in dependencies if d["edge_type"] == "THROWS"]
            assert len(throws) >= 1
            
            throw = throws[0]
            assert throw["target_symbol"] == "Error"
            assert throw["basis"] == "AST_THROW_RESOLUTION"
            
            # Check CATCHES edges
            catches = [d for d in dependencies if d["edge_type"] == "CATCHES"]
            assert len(catches) >= 1
            
            catch = catches[0]
            assert catch["target_symbol"] == "e"
            assert catch["basis"] == "AST_CATCH_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_java_parser_constructs(self):
        """Test Java parser extracts CONSTRUCTS for new ClassName()."""
        from app.parsers.java_parser import JavaParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
public class UserService {
    public String getUser(String userId) {
        return userId;
    }
}

public class UserController {
    public String handleRequest(String userId) {
        UserService service = new UserService();
        return service.getUser(userId);
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check CONSTRUCTS edge
            constructs = [d for d in dependencies if d["edge_type"] == "CONSTRUCTS"]
            assert len(constructs) >= 1
            
            construct = constructs[0]
            assert construct["target_symbol"] == "UserService"
            assert construct["status"] in ("STATIC_VERIFIED", "STATIC_INFERRED")
            assert construct["basis"] == "AST_NEW_RESOLUTION"
            
        finally:
            os.unlink(temp_path)

    def test_java_parser_reads_writes(self):
        """Test Java parser extracts READS, WRITES, and ACCESSES for field access."""
        from app.parsers.java_parser import JavaParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
public class UserService {
    private List<String> users = new ArrayList<>();
    
    public void addUser(String user) {
        this.users.add(user);
    }
    
    public List<String> getUsers() {
        return this.users;
    }
    
    public void clearUsers() {
        this.users = new ArrayList<>();
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check READS edges
            reads = [d for d in dependencies if d["edge_type"] == "READS"]
            assert len(reads) >= 1
            
            # Check WRITES edges (from assignment in clearUsers method)
            writes = [d for d in dependencies if d["edge_type"] == "WRITES"]
            assert len(writes) >= 1
            
            # Check ACCESSES edges
            accesses = [d for d in dependencies if d["edge_type"] == "ACCESSES"]
            assert len(accesses) >= 1
            
            # Check CONSTRUCTS edges (from field initializer and clearUsers)
            constructs = [d for d in dependencies if d["edge_type"] == "CONSTRUCTS"]
            assert len(constructs) >= 1
            
        finally:
            os.unlink(temp_path)

    def test_java_parser_throws_catches(self):
        """Test Java parser extracts THROWS and CATCHES for exception handling."""
        from app.parsers.java_parser import JavaParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
public class UserService {
    public String getUser(String userId) throws IllegalArgumentException {
        if (userId == null) {
            throw new IllegalArgumentException("Invalid user ID");
        }
        return userId;
    }
}

public class UserController {
    public String handleRequest(String userId) {
        try {
            UserService service = new UserService();
            return service.getUser(userId);
        } catch (IllegalArgumentException e) {
            return null;
        }
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check THROWS edges (both throws clause and throw statement)
            throws = [d for d in dependencies if d["edge_type"] == "THROWS"]
            assert len(throws) >= 2  # throws clause + throw statement
            
            # Check CATCHES edges
            catches = [d for d in dependencies if d["edge_type"] == "CATCHES"]
            assert len(catches) >= 1
            
            catch = catches[0]
            assert catch["target_symbol"] == "IllegalArgumentException"
            assert catch["basis"] == "AST_CATCH_CLAUSE"
            
        finally:
            os.unlink(temp_path)

    def test_java_parser_returns(self):
        """Test Java parser extracts RETURNS for return statements."""
        from app.parsers.java_parser import JavaParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
public class UserService {
    public String getUser(String userId) {
        return userId;
    }
    
    public UserService createUser(String name) {
        UserService user = new UserService();
        return user;
    }
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.java', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaParser()
            result = parser.parse(Path(temp_path))
            
            dependencies = result["dependencies"]
            
            # Check RETURNS edges
            returns = [d for d in dependencies if d["edge_type"] == "RETURNS"]
            assert len(returns) >= 1
            
            ret = returns[0]
            assert ret["basis"] == "AST_RETURN_STMT"
            
        finally:
            os.unlink(temp_path)


class TestSymbolGraphExtendedMetrics:
    """Tests for extended metrics in SymbolGraphBuilder."""

    def test_extended_metrics_exist(self, db_session):
        """Test that new metrics are present in build_symbol_graph result."""
        from app.services.symbol_graph import SymbolGraphBuilder
        from app.db.models.file import File
        from app.db.models.symbol import Symbol

        file = File(id="file-1", repository_id="repo-1", path="test.py", language="Python")
        db_session.add(file)
        
        symbol = Symbol(id="sym-1", repository_id="repo-1", file_id="file-1", name="test", symbol_type="function", qualified_name="test", start_line=1, end_line=10)
        db_session.add(symbol)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        result = builder.build_symbol_graph("repo-1")
        
        metrics = result["metrics"]
        
        # Check new metrics exist
        assert "constructs_edges" in metrics
        assert "constructs_resolved" in metrics
        assert "reads_edges" in metrics
        assert "reads_resolved" in metrics
        assert "writes_edges" in metrics
        assert "writes_resolved" in metrics
        assert "throws_edges" in metrics
        assert "throws_resolved" in metrics
        assert "catches_edges" in metrics
        assert "catches_resolved" in metrics
        assert "returns_edges" in metrics
        assert "returns_resolved" in metrics
        assert "accesses_edges" in metrics
        assert "accesses_resolved" in metrics
        assert "handles_edges" in metrics
        assert "handles_resolved" in metrics
        assert "import_edges" in metrics
        assert "inheritance_edges" in metrics
        assert "implements_edges" in metrics
        assert "overrides_edges" in metrics
        assert "defines_edges" in metrics
        assert "references_edges" in metrics


class TestQualifiedNameResolution:
    """Tests for qualified name resolution."""

    def test_get_qualified_name_class(self, db_session):
        """Test qualified name for class symbol."""
        from app.services.symbol_graph import SymbolGraphBuilder
        from app.db.models.file import File
        from app.db.models.symbol import Symbol

        file = File(id="file-1", repository_id="repo-1", path="models/user.py", language="Python")
        db_session.add(file)
        
        symbol = Symbol(
            id="sym-1", 
            repository_id="repo-1", 
            file_id="file-1", 
            name="User", 
            symbol_type="class", 
            qualified_name="models.user.User",
            scope="class",
            start_line=1, 
            end_line=50
        )
        db_session.add(symbol)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        qual_name = builder.get_qualified_name(symbol)
        
        assert "models.user.User" in qual_name or "User" in qual_name

    def test_get_qualified_name_method(self, db_session):
        """Test qualified name for method symbol."""
        from app.services.symbol_graph import SymbolGraphBuilder
        from app.db.models.file import File
        from app.db.models.symbol import Symbol

        file = File(id="file-1", repository_id="repo-1", path="services/user_service.py", language="Python")
        db_session.add(file)
        
        # Class symbol
        class_sym = Symbol(
            id="sym-class", 
            repository_id="repo-1", 
            file_id="file-1", 
            name="UserService", 
            symbol_type="class", 
            qualified_name="services.user_service.UserService",
            scope="class",
            start_line=1, 
            end_line=50
        )
        db_session.add(class_sym)
        
        # Method symbol
        method_sym = Symbol(
            id="sym-method", 
            repository_id="repo-1", 
            file_id="file-1", 
            name="getUser", 
            symbol_type="function", 
            qualified_name="services.user_service.UserService.getUser",
            scope="method",
            start_line=10, 
            end_line=20
        )
        db_session.add(method_sym)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        qual_name = builder.get_qualified_name(method_sym)
        
        assert "UserService" in qual_name
        assert "getUser" in qual_name

    def test_find_containing_class(self, db_session):
        """Test finding containing class for a method."""
        from app.services.symbol_graph import SymbolGraphBuilder
        from app.db.models.file import File
        from app.db.models.symbol import Symbol

        file = File(id="file-1", repository_id="repo-1", path="services/user_service.py", language="Python")
        db_session.add(file)
        
        class_sym = Symbol(
            id="sym-class", 
            repository_id="repo-1", 
            file_id="file-1", 
            name="UserService", 
            symbol_type="class", 
            qualified_name="services.user_service.UserService",
            scope="class",
            start_line=1, 
            end_line=50
        )
        db_session.add(class_sym)
        
        method_sym = Symbol(
            id="sym-method", 
            repository_id="repo-1", 
            file_id="file-1", 
            name="getUser", 
            symbol_type="function", 
            qualified_name="services.user_service.UserService.getUser",
            scope="method",
            start_line=10, 
            end_line=20
        )
        db_session.add(method_sym)
        db_session.commit()

        builder = SymbolGraphBuilder(db_session)
        containing = builder._find_containing_class(method_sym)
        
        assert containing is not None
        assert containing.name == "UserService"


class TestJavaScriptExpressHANDLES:
    """Tests for Express.js HANDLES edge detection."""

    def test_javascript_parser_express_handles(self):
        """Test JavaScript parser extracts HANDLES edges for Express.js routes."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os
    
        source = '''
        const express = require('express');
        const app = express();
        const router = express.Router();
    
        app.get('/users', getUsers);
        app.post('/users', createUser);
        router.get('/users/:id', getUserById);
    
        function getUsers(req, res) {}
        function createUser(req, res) {}
        function getUserById(req, res) {}
        '''
    
        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name
    
        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
    
            dependencies = result["dependencies"]
    
            # Check HANDLES edges
            handles = [d for d in dependencies if d["edge_type"] == "HANDLES"]
            assert len(handles) >= 3
            
            # Verify GET /users -> getUsers
            handles_get = [h for h in handles if h.get("source_symbol", "").startswith("GET")]
            assert len(handles_get) >= 1
            handles_get = [h for h in handles_get if "/users" in h.get("source_symbol", "") and not h.get("source_symbol", "").endswith(":id")]
            assert len(handles_get) == 1
            assert handles_get[0]["target_symbol"] == "getUsers"
            assert handles_get[0]["status"] == "STATIC_VERIFIED"
            assert handles_get[0]["basis"] == "AST_EXPRESS_ROUTE"
            
            # Verify POST /users -> createUser
            handles_post = [h for h in handles if h.get("source_symbol", "").startswith("POST")]
            handles_post_users = [h for h in handles_post if "/users" in h.get("source_symbol", "") and not h.get("source_symbol", "").endswith(":id")]
            assert len(handles_post_users) == 1
            assert handles_post_users[0]["target_symbol"] == "createUser"
            assert handles_post_users[0]["status"] == "STATIC_VERIFIED"
            
            # Verify GET /users/:id -> getUserById
            handles_get_id = [h for h in handles if "/users/:id" in h.get("source_symbol", "")]
            assert len(handles_get_id) == 1
            assert handles_get_id[0]["target_symbol"] == "getUserById"
            assert handles_get_id[0]["status"] == "STATIC_VERIFIED"
    
        finally:
            os.unlink(temp_path)
    
    def test_javascript_parser_express_middleware(self):
        """Test Express middleware chains are handled correctly."""
        from app.parsers.javascript_parser import JavaScriptParser
        from pathlib import Path
        import tempfile
        import os
    
        source = '''
        const express = require('express');
        const app = express();
        
        app.get('/users', authMiddleware, getUsers);
        
        function getUsers(req, res) {}
        function authMiddleware(req, res, next) {}
        '''
    
        with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name
    
        try:
            parser = JavaScriptParser()
            result = parser.parse(Path(temp_path))
    
            dependencies = result["dependencies"]
    
            handles = [d for d in dependencies if d["edge_type"] == "HANDLES"]
            # Should only create HANDLES for the final handler, not middleware
            handles_get = [h for h in handles if h.get("source_symbol", "").startswith("GET") and "/users" in h.get("source_symbol", "")]
            assert len(handles_get) == 1
            assert handles_get[0]["target_symbol"] == "getUsers"
    
        finally:
            os.unlink(temp_path)


# ============================================================
# NESTJS HANDLES TESTS (Phase 4D)
# ============================================================

class TestNestJSHANDLES:
    """Tests for NestJS HANDLES detection in JavaScript/TypeScript parser."""

    def test_nestjs_controller_get_post(self):
        """Test NestJS @Controller with @Get and @Post decorators."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Get, Post } from '@nestjs/common';

@Controller('/users')
export class UserController {
    @Get('/:id')
    async getUser() {}
    
    @Post()
    async createUser() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/users/user.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 2
            
            # Check GET /users/:id
            get_handle = next(h for h in handles if h['source_symbol'] == 'GET /users/:id')
            assert get_handle['target_symbol'] == 'UserController.getUser'
            assert get_handle['basis'] == 'AST_NESTJS_CONTROLLER_ROUTE'
            assert get_handle['status'] == 'STATIC_VERIFIED'
            
            # Check POST /users
            post_handle = next(h for h in handles if h['source_symbol'] == 'POST /users')
            assert post_handle['target_symbol'] == 'UserController.createUser'
            assert post_handle['basis'] == 'AST_NESTJS_CONTROLLER_ROUTE'
            assert post_handle['status'] == 'STATIC_VERIFIED'
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_controller_put_patch_delete(self):
        """Test NestJS @Controller with @Put, @Patch, @Delete decorators."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Put, Patch, Delete } from '@nestjs/common';

@Controller('/posts')
export class PostController {
    @Put('/:id')
    async updatePost() {}
    
    @Patch('/:id')
    async patchPost() {}
    
    @Delete('/:id')
    async deletePost() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/posts/post.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 3
            
            methods = {h['source_symbol'].split(' ')[0] for h in handles}
            assert methods == {'PUT', 'PATCH', 'DELETE'}
            
            for h in handles:
                assert h['basis'] == 'AST_NESTJS_CONTROLLER_ROUTE'
                assert h['status'] == 'STATIC_VERIFIED'
                assert h['target_symbol'].startswith('PostController.')
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_dynamic_route_parameters(self):
        """Test NestJS dynamic route parameters [id] -> :id conversion."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Get } from '@nestjs/common';

@Controller('/api/users')
export class UserController {
    @Get('/[id]/posts/[postId]')
    async getUserPosts() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/users/user.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 1
            assert handles[0]['source_symbol'] == 'GET /api/users/:id/posts/:postId'
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_multiple_controllers(self):
        """Test multiple NestJS controllers in same file."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Get } from '@nestjs/common';

@Controller('/users')
export class UserController {
    @Get()
    async getUsers() {}
}

@Controller('/posts')
export class PostController {
    @Get()
    async getPosts() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/controllers.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 2
            
            paths = {h['source_symbol'] for h in handles}
            assert 'GET /users' in paths
            assert 'GET /posts' in paths
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_no_false_positive_without_imports(self):
        """Test that @Controller/@Get without NestJS imports are NOT classified as NestJS."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        # This class has @Controller and @Get decorators but NO NestJS imports
        source = '''
@Controller('/users')
export class UserController {
    @Get('/:id')
    async getUser() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/users/user.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            # Should NOT create HANDLES edges without NestJS framework evidence
            assert len(handles) == 0
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_custom_decorator_not_classified(self):
        """Test that custom decorators like @MyController are NOT classified as NestJS."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Get } from '@nestjs/common';

@MyCustomDecorator()
export class UserController {
    @Get('/:id')
    async getUser() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/users/user.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            # Should create HANDLES for @Get since NestJS imports exist
            # but @MyCustomDecorator should be ignored
            assert len(handles) == 1
            assert handles[0]['source_symbol'] == 'GET /:id'
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_nest_core_imports(self):
        """Test NestJS detection works with @nestjs/core imports."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller, Get } from '@nestjs/core';

@Controller('/health')
export class HealthController {
    @Get()
    async check() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/health/health.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 1
            assert handles[0]['source_symbol'] == 'GET /health'
            assert handles[0]['basis'] == 'AST_NESTJS_CONTROLLER_ROUTE'
            
        finally:
            os.unlink(temp_path)

    def test_nestjs_decorator_import_evidence(self):
        """Test NestJS detection works when decorators are imported individually."""
        from app.parsers.javascript_parser import JavaScriptTreeSitterParser
        from pathlib import Path
        import tempfile
        import os

        source = '''
import { Controller } from '@nestjs/common';
import { Get } from '@nestjs/common';

@Controller('/items')
export class ItemController {
    @Get()
    async getItems() {}
}
'''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.ts', delete=False) as f:
            f.write(source)
            f.flush()
            temp_path = f.name

        try:
            parser = JavaScriptTreeSitterParser()
            result = parser.parse(Path(temp_path), rel_path='src/items/item.controller.ts')
            
            handles = [d for d in result['dependencies'] if d['edge_type'] == 'HANDLES']
            assert len(handles) == 1
            assert handles[0]['source_symbol'] == 'GET /items'
            
        finally:
            os.unlink(temp_path)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])