# Test full pipeline: parser -> symbol_graph -> SymbolEdge
import os
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"

import tempfile
import shutil
import sys
from pathlib import Path

sys.path.insert(0, '/Users/dhanushursmk/Documents/Repo/repobrain/apps/api')

# Create test source files
controller_source = '''
from app.services.auth_service import AuthService

async def login(username: str, password: str):
    return AuthService.login(username, password)
'''

service_source = '''
from app.repositories.user_repository import UserRepository
from app.services.audit_service import AuditService

class AuthService:
    def __init__(self):
        self.user_repo = UserRepository()
        self.audit_service = AuditService()
    
    def login(self, username: str, password: str) -> bool:
        user = self.user_repo.find_by_email(username)
        if user and user.check_password(password):
            self.audit_service.record_login(user.id)
            return True
        return False

    def register(self, username: str, email: str, password: str):
        if self.user_repo.find_by_email(email):
            raise ValueError("Email exists")
        user = self.user_repo.create(username, email, password)
        self.audit_service.record_login(user.id)
        return user
'''

repo_source = '''
from app.database import Database

class UserRepository:
    def __init__(self):
        self.db = Database()
    
    def find_by_email(self, email: str):
        return self.db.query("SELECT * FROM users WHERE email = ?", (email,))

    def create(self, username: str, email: str, password: str):
        self.db.execute("INSERT INTO users VALUES (?, ?, ?)", (username, email, password))
'''

db_source = '''
class Database:
    def query(self, sql: str, params: tuple):
        pass

    def execute(self, sql: str, params: tuple):
        pass
'''

audit_source = '''
class AuditService:
    def record_login(self, user_id: int):
        pass
'''

def run_test():
    # Create temp directory structure
    temp_dir = tempfile.mkdtemp()
    try:
        files = {
            "app/controllers/auth.py": controller_source,
            "app/services/auth_service.py": service_source,
            "app/repositories/user_repository.py": repo_source,
            "app/database.py": db_source,
            "app/services/audit_service.py": audit_source,
        }
        
        for rel_path, content in files.items():
            full_path = Path(temp_dir) / rel_path
            full_path.parent.mkdir(parents=True, exist_ok=True)
            full_path.write_text(content)
        
        # Now test the full pipeline using the actual ingestion
        from app.db.session import engine, SessionLocal
        from app.db.base import Base
        from app.db.models.repository import Repository
        from app.db.models.file import File
        from app.db.models.symbol import Symbol
        from app.db.models.dependency_edge import DependencyEdge
        from app.services.symbol_graph import build_symbol_graph
        from app.parsers.python_parser import PythonParser
        
        # Create tables
        Base.metadata.create_all(bind=engine)
        
        db = SessionLocal()
        try:
            # Create repository
            repo = Repository(
                id="test_pipeline",
                name="test-pipeline",
                full_name="test/test-pipeline",
                repo_url="https://github.com/test/test-pipeline",
                default_branch="main",
                status="completed",
            )
            db.add(repo)
            db.commit()
            db.refresh(repo)
            
            # Create file records and parse
            file_records = {}
            parser = PythonParser()
            for rel_path, content in files.items():
                full_path = Path(temp_dir) / rel_path
                file_record = File(
                    repository_id=repo.id,
                    path=rel_path,
                    language="python",
                    file_kind="source",
                    line_count=len(content.splitlines()),
                    is_test=False,
                    is_generated=False,
                    is_vendor=False,
                    content=content,
                )
                db.add(file_record)
                db.commit()
                db.refresh(file_record)
                file_records[rel_path] = file_record
                
                # Parse and store symbols
                parse_result = parser.parse(full_path)
                for sym in parse_result.get("symbols", []):
                    symbol = Symbol(
                        repository_id=repo.id,
                        file_id=file_record.id,
                        name=sym["name"],
                        qualified_name=sym.get("qualified_name"),
                        symbol_type=sym["symbol_type"],
                        signature=sym.get("signature"),
                        start_line=sym["start_line"],
                        end_line=sym["end_line"],
                        summary=sym.get("summary"),
                    )
                    db.add(symbol)
                db.commit()
                
                # Store dependencies
                for dep in parse_result.get("dependencies", []):
                    dep_edge = DependencyEdge(
                        repository_id=repo.id,
                        source_file_id=file_record.id,
                        target_file_id=file_record.id,  # placeholder
                        edge_type=dep.get("edge_type"),
                        source_ref=dep.get("source_ref"),
                        target_ref=dep.get("target_ref"),
                        target_qualified=dep.get("target_qualified"),
                        line_start=dep.get("line_start", 1),
                        line_end=dep.get("line_end", 1),
                        source_line=dep.get("source_line", 1),
                        status=dep.get("status", "UNRESOLVED"),
                        basis=dep.get("basis"),
                    )
                    db.add(dep_edge)
                db.commit()
            
            # Build symbol graph
            result = build_symbol_graph(db, repo.id)
            print("=== SYMBOL GRAPH METRICS ===")
            for k, v in result["metrics"].items():
                print(f"  {k}: {v}")
            
            # Check SymbolEdges
            from app.db.models.symbol_edge import SymbolEdge
            edges = db.query(SymbolEdge).filter(SymbolEdge.repository_id == repo.id).all()
            print(f"\n=== SYMBOLEDGES ({len(edges)}) ===")
            for e in edges:
                src = db.query(Symbol).filter(Symbol.id == e.source_symbol_id).first()
                tgt = db.query(Symbol).filter(Symbol.id == e.target_symbol_id).first()
                if src and tgt:
                    print(f"  {src.qualified_name} -> {tgt.qualified_name} ({e.status}) line={e.source_line}")
            
        finally:
            db.close()
    finally:
        shutil.rmtree(temp_dir)

if __name__ == "__main__":
    run_test()