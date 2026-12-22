from pathlib import Path
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, defer
from sqlalchemy.orm.attributes import flag_modified

from app.db.models.dependency_edge import DependencyEdge
from app.db.models.file import File
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.symbol import Symbol
from app.db.models.repository import Repository
from app.parsers.javascript_parser import JavaScriptParser
from app.parsers.python_parser import PythonParser
from app.parsers.java_parser import JavaParser
from app.parsers.go_parser import GoParser
from app.utils.path_utils import normalize_repo_snapshot_path
from app.services.graph_service import GraphService
from app.llm.providers import get_chat_provider
import logging

logger = logging.getLogger(__name__)

class SemanticService:
    def __init__(self, db: Session):
        self.db = db
        self.parsers = [
            PythonParser(),
            JavaScriptParser(),
            JavaParser(),
            GoParser(),
        ]
        self.graph_service = GraphService(db)

    def _get_repo_root(self, repository: Repository) -> Path | None:
        snapshot = self.db.scalar(
            select(RepoSnapshot)
            .where(RepoSnapshot.repository_id == repository.id)
            .order_by(RepoSnapshot.created_at.desc())
            .limit(1)
        )

        if not snapshot:
            return None

        return normalize_repo_snapshot_path(snapshot.local_path)

    def _get_parser_for_language(self, language: str | None):
        if language == "Python":
            return self.parsers[0]

        if language in {"JavaScript", "TypeScript"}:
            return self.parsers[1]

        if language == "Java":
            return self.parsers[2]

        if language == "Go":
            return self.parsers[3]

        return None

    def parse_repository(self, repository: Repository) -> dict:
        repo_root = self._get_repo_root(repository)
        if not repo_root:
            raise ValueError("No repository snapshot found")

        self.db.execute(delete(Symbol).where(Symbol.repository_id == repository.id))
        self.db.execute(delete(DependencyEdge).where(DependencyEdge.repository_id == repository.id))

        # Identify files ready for semantic parsing (chunked to prevent memory bloat on large repos)
        # We defer File.content to avoid OOM crashes when loading 10,000+ files.
        stmt = select(File).options(defer(File.content)).where(
            File.repository_id == repository.id,
            File.parse_status.in_(["content_extracted", "failed"]),
            File.file_kind.in_({"source", "test", "config", "build", "script"})
        )

        files_to_parse = list(self.db.scalars(stmt).all())
        
        # Priority sorting: root files, configs, and main entrypoints first
        def get_priority(f: File) -> int:
            path_str = f.path.lower()
            basename = path_str.split("/")[-1]
            if "/" not in path_str: return 0 # Root files are highest priority
            if basename in {"package.json", "pyproject.toml", "cargo.toml", "pom.xml", "build.gradle", "dockerfile", "main.ts", "app.py"}: return 0
            if any(x in path_str for x in {"/docs/", "/tests/", "/examples/", "/fixtures/", "/generated/", "/vendor/", "/dist/"}): return 10
            return 5
            
        files_to_parse.sort(key=get_priority)
        
        # REMOVED: Hard caps on file parsing
        # Use streaming/chunked processing with progress checkpoints instead
        parsed_files = 0
        failed_files = 0
        skipped_files = 0
        total_symbols = 0
        total_dependencies = 0

        for idx, file_record in enumerate(files_to_parse):
            try:
                file_path = repo_root / file_record.path

                if not file_path.exists() or not file_path.is_file():
                    file_record.parse_status = "failed: missing_on_disk"
                    failed_files += 1
                    continue

                # PREVENT PATHOLOGICAL SLOWDOWNS: Skip massive files (e.g. bundled/vendor JS, heavy auto-generated code)
                file_size = file_path.stat().st_size
                if file_size > 512 * 1024 or (file_record.line_count and file_record.line_count > 8000):
                    file_record.parse_status = "skipped_large"
                    skipped_files += 1
                    continue

                # Create a new parser instance for each file to ensure thread safety
                from app.parsers.python_parser import PythonParser
                from app.parsers.javascript_parser import JavaScriptParser
                from app.parsers.java_parser import JavaParser
                from app.parsers.go_parser import GoParser
                
                parser_map = {
                    "Python": PythonParser(),
                    "JavaScript": JavaScriptParser(),
                    "TypeScript": JavaScriptParser(),
                    "Java": JavaParser(),
                    "Go": GoParser(),
                }
                parser = parser_map.get(file_record.language)
                
                if not parser:
                    # Still content_extracted or considered skipped specifically for symbols
                    file_record.parse_status = "parsed"
                    skipped_files += 1
                    continue

                result = parser.parse(file_path, rel_path=file_record.path)

                if result.get("error"):
                    file_record.parse_status = "failed"
                    failed_files += 1
                    continue

                # REMOVED: max_items cap - process all extracted symbols and dependencies
                extracted_symbols = result.get("symbols", [])
                extracted_deps = result.get("dependencies", [])

                for symbol_data in extracted_symbols:
                    symbol = Symbol(
                        repository_id=repository.id,
                        file_id=file_record.id,
                        name=symbol_data["name"][:255],  # ensure safe length
                        qualified_name=str(symbol_data.get("qualified_name"))[:500] if symbol_data.get("qualified_name") else None,
                        symbol_type=symbol_data["symbol_type"],
                        signature=str(symbol_data.get("signature"))[:1000] if symbol_data.get("signature") else None,
                        start_line=symbol_data.get("start_line", 0),
                        end_line=symbol_data.get("end_line", 0),
                        summary=str(symbol_data.get("summary"))[:2000] if symbol_data.get("summary") else None,
                    )
                    self.db.add(symbol)
                    total_symbols += 1

                for dep_data in extracted_deps:
                    # Extract line information: use source_line for line_start, default line_end to source_line + 1
                    source_line = dep_data.get("source_line")
                    line_start = dep_data.get("line_start") or dep_data.get("source_line")
                    line_end = dep_data.get("line_end") or (dep_data.get("source_line", 0) + 1)
                    
                    # Convert status to verified flag
                    dep_status = dep_data.get("status")
                    is_verified = dep_data.get("verified", False) or (dep_status == "STATIC_VERIFIED")
                    
                    edge = DependencyEdge(
                        repository_id=repository.id,
                        source_file_id=file_record.id,
                        target_file_id=None,
                        edge_type=dep_data["edge_type"],
                        source_ref=str(dep_data.get("source_ref"))[:255] if dep_data.get("source_ref") else None,
                        target_ref=str(dep_data.get("target_ref"))[:255] if dep_data.get("target_ref") else None,
                        target_qualified=str(dep_data.get("target_qualified"))[:255] if dep_data.get("target_qualified") else None,
                        source_symbol=str(dep_data.get("source_symbol"))[:255] if dep_data.get("source_symbol") else None,
                        target_symbol=str(dep_data.get("target_symbol"))[:255] if dep_data.get("target_symbol") else None,
                        receiver=str(dep_data.get("receiver"))[:255] if dep_data.get("receiver") else None,
                        line_start=line_start,
                        line_end=line_end,
                        source_line=dep_data.get("source_line"),
                        source_column=dep_data.get("source_column"),
                        status=dep_status,
                        basis=dep_data.get("basis"),
                        verified=is_verified,
                        source_context=str(dep_data.get("source_context"))[:2000] if dep_data.get("source_context") else None,
                    )
                    self.db.add(edge)
                    total_dependencies += 1

                file_record.parse_status = "parsed"
                parsed_files += 1

                # Populate imports_list for fast fallback inference in graph queries
                imports_list = result.get("imports_list", "")
                if imports_list:
                    file_record.imports_list = imports_list[:4000]  # cap to column budget
                
                # Periodically commit and clear identity map to prevent monolithic session bloat
                if idx % 200 == 0:
                    self.db.commit()
                else:
                    self.db.flush()

            except Exception as _file_parse_err:
                import traceback
                self.db.rollback()
                # NON-FATAL: parser crash or DB flush error on this file -- mark it and continue
                failed_files += 1
                logger.error(f"[SemanticService] Parser/DB exception for {file_record.path}: {_file_parse_err}\n{traceback.format_exc()}")
                try:
                    from sqlalchemy import update
                    self.db.execute(
                        update(File)
                        .where(File.id == file_record.id)
                        .values(parse_status="failed")
                    )
                    self.db.commit()
                except Exception as inner_err:
                    logger.error(f"[SemanticService] Failed to mark file {file_record.path} as failed: {inner_err}")
                    self.db.rollback()


        repository.total_symbols = total_symbols
        self.db.commit()

        # Step 3: Resolve Dependency Graph
        resolved = self.graph_service.resolve_repository_dependencies(repository.id)

        # NOTE: enrich_repository_edges is NOT called here -- it runs inside
        # finalize_parsing() to avoid double execution when tasks_ingest.py
        # calls both parse_repository() and finalize_parsing() in sequence.

        return {
            "parsed_files": parsed_files,
            "failed_files": failed_files,
            "skipped_files": skipped_files,
            "total_symbols": total_symbols,
            "total_dependencies": total_dependencies,
            "resolved_dependencies": resolved,
            "enriched_edges": {},  # populated by finalize_parsing()
        }

    def enrich_repository(self, repository: Repository) -> dict:
        """
        Uses an LLM to generate a high-level summary of the repository based on 
        README, manifests, and file headers.
        """
        chat_provider = get_chat_provider()
        if not chat_provider:
            return {"status": "skipped", "reason": "No LLM provider available"}

        # Fetch README and entry points for project-level summary
        readme = self.db.scalar(
            select(File).where(File.repository_id == repository.id, File.path.ilike("%README.md%"))
        )
        package_json = self.db.scalar(
            select(File).where(File.repository_id == repository.id, File.path == "package.json")
        )
        pyproject = self.db.scalar(
            select(File).where(File.repository_id == repository.id, File.path == "pyproject.toml")
        )

        metadata_context = []
        if readme and readme.content:
            metadata_context.append(f"README.md:\n{readme.content[:4000]}")
        if package_json and package_json.content:
            metadata_context.append(f"package.json:\n{package_json.content}")
        if pyproject and pyproject.content:
            metadata_context.append(f"pyproject.toml:\n{pyproject.content}")

        if not metadata_context:
            return {"status": "skipped", "reason": "No metadata files found"}

        system_prompt = (
            "You are a repository assistant. Summarize the following project information "
            "into a 3-paragraph executive summary covering:\n"
            "1. Purpose & Core Functionality\n"
            "2. Tech Stack & Primary Core Logic\n"
            "3. Key Entrypoints & Architecture\n"
            "Be technical, concise, and accurate."
        )
        user_prompt = "\n\n".join(metadata_context)

        try:
            summary = chat_provider.answer(system_prompt, user_prompt)
            repository.summary = summary
            self.db.commit()
            return {"status": "completed", "summary": summary}
        except Exception as e:
            logger.error(f"Enrichment failed: {e}")
            return {"status": "error", "message": str(e)}

    def list_symbols(
        self,
        repository_id: str,
        file_id: str | None = None,
        symbol_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Symbol], int]:
        base_stmt = select(Symbol).where(Symbol.repository_id == repository_id)

        if file_id:
            base_stmt = base_stmt.where(Symbol.file_id == file_id)

        if symbol_type:
            base_stmt = base_stmt.where(Symbol.symbol_type == symbol_type)

        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total = self.db.scalar(count_stmt) or 0

        stmt = base_stmt.order_by(Symbol.name.asc()).offset(offset).limit(limit)
        items = list(self.db.scalars(stmt).all())

        return items, total

    def list_dependencies(
        self,
        repository_id: str,
        edge_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[DependencyEdge], int]:
        base_stmt = select(DependencyEdge).where(DependencyEdge.repository_id == repository_id)

        if edge_type:
            base_stmt = base_stmt.where(DependencyEdge.edge_type == edge_type)

        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total = self.db.scalar(count_stmt) or 0

        stmt = base_stmt.order_by(DependencyEdge.created_at.desc()).offset(offset).limit(limit)
        items = list(self.db.scalars(stmt).all())

        return items, total

    def parse_files_batch(self, repository: Repository, files_to_parse: list[File], repo_root: Path) -> dict:
        import concurrent.futures
        
        def get_priority(f: File) -> int:
            path_str = f.path.lower()
            basename = path_str.split("/")[-1]
            if "/" not in path_str: return 0 # Root files are highest priority
            if basename in {"package.json", "pyproject.toml", "cargo.toml", "pom.xml", "build.gradle", "dockerfile", "main.ts", "app.py"}: return 0
            if any(x in path_str for x in {"/docs/", "/tests/", "/examples/", "/fixtures/", "/generated/", "/vendor/", "/dist/"}): return 10
            return 5
        
        is_huge_repo = getattr(repository, 'repo_tier', '') == 'huge'
        
        # Filter out files that are not parseable
        valid_files = [f for f in files_to_parse if f.file_kind in {"source", "test", "config", "build", "script"} and (f.parse_status == "content_extracted" or (f.parse_status or "").startswith("failed"))]

        parsed_files = 0
        failed_files = 0
        skipped_files = 0
        total_symbols = 0
        total_dependencies = 0

        # Delete old symbols and edges for these specific files before re-parsing
        from sqlalchemy import delete
        file_ids = [f.id for f in files_to_parse]
        if file_ids:
            chunk_size = 500
            for i in range(0, len(file_ids), chunk_size):
                self.db.execute(delete(Symbol).where(Symbol.file_id.in_(file_ids[i:i + chunk_size])))
                self.db.execute(delete(DependencyEdge).where(DependencyEdge.source_file_id.in_(file_ids[i:i + chunk_size])))
            self.db.commit()

        def _parse_single_file(file_record: File) -> dict:
            try:
                if (file_record.parse_status != "content_extracted" and not (file_record.parse_status or "").startswith("failed")) or file_record.file_kind not in {"source", "test", "config", "build", "script"}:
                    return {"status": "skipped", "reason": "not_parseable"}

                file_path = repo_root / file_record.path
                if not file_path.exists() or not file_path.is_file():
                    return {"status": "failed", "reason": "missing_on_disk"}

                if is_huge_repo and get_priority(file_record) >= 10:
                    return {"status": "skipped_low_priority"}

                file_size = file_path.stat().st_size if file_path.exists() else 0
                if file_size > 512 * 1024 or (file_record.line_count and file_record.line_count > 8000):
                    return {"status": "skipped_large"}

                # Create a new parser instance for each file to ensure thread safety
                from app.parsers.python_parser import PythonParser
                from app.parsers.javascript_parser import JavaScriptParser
                from app.parsers.java_parser import JavaParser
                from app.parsers.go_parser import GoParser
                
                parser_map = {
                    "Python": PythonParser(),
                    "JavaScript": JavaScriptParser(),
                    "TypeScript": JavaScriptParser(),
                    "Java": JavaParser(),
                    "Go": GoParser(),
                }
                parser = parser_map.get(file_record.language)
                
                if not parser:
                    return {"status": "parsed", "symbols": [], "dependencies": []}

                result = parser.parse(file_path, rel_path=file_record.path)
                if result.get("error"):
                    return {"status": "failed", "reason": "parser_error"}
                    
                return {"status": "parsed", "result": result}
            except Exception as e:
                return {"status": "failed", "error": str(e)}

        all_symbols = []
        all_edges = []
        all_orm_evidence = []
        
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_file = {executor.submit(_parse_single_file, f): f for f in files_to_parse}
            
            for future in concurrent.futures.as_completed(future_to_file):
                file_record = future_to_file[future]
                try:
                    res = future.result()
                    status = res.get("status")
                    if status == "skipped":
                        continue
                    elif status == "skipped_low_priority":
                        file_record.parse_status = "skipped_low_priority"
                        skipped_files += 1
                    elif status == "skipped_large":
                        file_record.parse_status = "skipped_large"
                        skipped_files += 1
                    elif status == "failed":
                        file_record.parse_status = "failed: " + res.get("reason", "unknown")
                        failed_files += 1
                        if "error" in res:
                            logger.error(f"[SemanticService] Parser exception for {file_record.path}: {res['error']}")
                    elif status == "parsed":
                        file_record.parse_status = "parsed"
                        if "result" not in res:
                            skipped_files += 1
                            continue
                        
                        parsed_files += 1
                        result = res["result"]
                        
                        # REMOVED: max_items cap - process all extracted symbols and dependencies
                        extracted_symbols = result.get("symbols", [])
                        extracted_deps = result.get("dependencies", [])

                        for symbol_data in extracted_symbols:
                            all_symbols.append(
                                Symbol(
                                    repository_id=repository.id,
                                    file_id=file_record.id,
                                    name=symbol_data["name"][:255],
                                    qualified_name=str(symbol_data.get("qualified_name"))[:500] if symbol_data.get("qualified_name") else None,
                                    symbol_type=symbol_data["symbol_type"],
                                    signature=str(symbol_data.get("signature"))[:1000] if symbol_data.get("signature") else None,
                                    start_line=symbol_data.get("start_line", 0),
                                    end_line=symbol_data.get("end_line", 0),
                                    summary=str(symbol_data.get("summary"))[:2000] if symbol_data.get("summary") else None,
                                )
                            )

                        try:
                            for dep_data in extracted_deps:
                                # Extract line information: use source_line for line_start, default line_end to source_line + 1
                                source_line = dep_data.get("source_line")
                                line_start = dep_data.get("line_start") or dep_data.get("source_line")
                                line_end = dep_data.get("line_end") or (dep_data.get("source_line", 0) + 1)

                                # Convert status to verified flag
                                dep_status = dep_data.get("status")
                                is_verified = dep_data.get("verified", False) or (dep_status == "STATIC_VERIFIED")

                                all_edges.append(
                                    DependencyEdge(
                                        repository_id=repository.id,
                                        source_file_id=file_record.id,
                                        target_file_id=None,
                                        edge_type=dep_data["edge_type"],
                                        source_ref=str(dep_data.get("source_ref"))[:255] if dep_data.get("source_ref") else None,
                                        target_ref=str(dep_data.get("target_ref"))[:255] if dep_data.get("target_ref") else None,
                                        target_qualified=str(dep_data.get("target_qualified"))[:255] if dep_data.get("target_qualified") else None,
                                        source_symbol=str(dep_data.get("source_symbol"))[:255] if dep_data.get("source_symbol") else None,
                                        target_symbol=str(dep_data.get("target_symbol"))[:255] if dep_data.get("target_symbol") else None,
                                        receiver=str(dep_data.get("receiver"))[:255] if dep_data.get("receiver") else None,
                                        line_start=line_start,
                                        line_end=line_end,
                                        source_line=dep_data.get("source_line"),
                                        source_column=dep_data.get("source_column"),
                                        status=dep_data.get("status"),
                                        basis=dep_data.get("basis"),
                                        verified=is_verified,
                                        confidence=dep_data.get("confidence"),
                                        source_context=str(dep_data.get("source_context"))[:2000] if dep_data.get("source_context") else None,
                                        target_context=str(dep_data.get("target_context"))[:2000] if dep_data.get("target_context") else None,
                                    )
                                )
                        except Exception as dep_exc:
                            logger.error(f"[SemanticService] Dependency extraction failed for {file_record.path}: {dep_exc}")
                            # Continue processing other dependencies

                        imports_list = result.get("imports_list", "")
                        if imports_list:
                            file_record.imports_list = imports_list[:4000]
                        
                        # Collect ORM evidence from parser result
                        orm_evidence = result.get("orm_evidence")
                        if orm_evidence:
                            all_orm_evidence.append({
                                "repository_id": repository.id,
                                "file_id": file_record.id,
                                "file_path": file_record.path,
                                "orm_evidence": orm_evidence
                            })

                except Exception as exc:
                    logger.error(f"[SemanticService] Parser exception for {file_record.path}: {exc}")
                    file_record.parse_status = "failed"
                    failed_files += 1
                    
        # Batch insert symbols and edges
        if all_symbols:
            # We insert in chunks of 5000 to avoid hitting sqlite/postgres limits
            chunk_size = 5000
            for i in range(0, len(all_symbols), chunk_size):
                self.db.add_all(all_symbols[i:i + chunk_size])
            total_symbols = len(all_symbols)
            
        if all_edges:
            chunk_size = 5000
            for i in range(0, len(all_edges), chunk_size):
                self.db.add_all(all_edges[i:i + chunk_size])
            total_dependencies = len(all_edges)
            
        self.db.commit()
        
        # Persist ORM evidence
        if all_orm_evidence:
            self._persist_orm_evidence(repository.id, all_orm_evidence)
        
        return {
            "parsed_files": parsed_files,
            "failed_files": failed_files,
            "skipped_files": skipped_files,
            "total_symbols": total_symbols,
            "total_dependencies": total_dependencies,
        }

    def _persist_orm_evidence(self, repository_id: str, all_orm_evidence: list) -> None:
        """Persist ORM evidence to the database."""
        from app.db.models.orm_evidence import (
            OrmModelEvidence, RepositoryEvidence, DatabaseClientEvidence,
            OrmQueryEvidence, RawSqlEvidence, DatabaseEngineEvidence, OrmEvidence,
            OrmColumnEvidence, OrmRelationshipEvidence, OrmFramework,
            OrmRelationshipType, DatabaseEngine, EvidenceStatus
        )
        import uuid
        
        # Aggregate counts
        models = []
        repositories = []
        database_clients = []
        queries = []
        raw_sql = []
        database_engines = []
        relationships = []
        
        verified_models = 0
        inferred_models = 0
        unknown_models = 0
        verified_repositories = 0
        inferred_repositories = 0
        unknown_repositories = 0
        verified_clients = 0
        verified_queries = 0
        verified_raw_sql = 0
        verified_engines = 0
        
        for oev in all_orm_evidence:
            oe = oev["orm_evidence"]
            if not oe:
                continue
            
            # Process models
            for model in oe.get("models", []):
                model_id = str(uuid.uuid4())
                prov = model.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_models += 1
                elif prov == "INFERRED":
                    inferred_models += 1
                else:
                    unknown_models += 1
                
                models.append({
                    "id": model_id,
                    "repository_id": repository_id,
                    "symbol_id": model.get("symbol_id", ""),
                    "name": model.get("name", ""),
                    "orm_framework": model.get("orm_framework", "JPA"),
                    "table_name": model.get("table_name"),
                    "schema_name": model.get("schema_name"),
                    "primary_keys": model.get("primary_keys", []),
                    "indexes": model.get("indexes", []),
                    "provenance": prov,
                    "evidence": model.get("evidence", []),
                    "language": model.get("language"),
                    "file_path": model.get("file_path"),
                    "line": model.get("line"),
                    "end_line": model.get("end_line"),
                })
                
                # Process columns
                for col in model.get("columns", []):
                    col_prov = col.get("provenance", "UNKNOWN")
                    self.db.add(OrmColumnEvidence(
                        id=str(uuid.uuid4()),
                        orm_model_id=model_id,
                        name=col.get("name", ""),
                        column_name=col.get("column_name"),
                        data_type=col.get("data_type"),
                        is_primary_key=col.get("is_primary_key", False),
                        is_foreign_key=col.get("is_foreign_key", False),
                        is_nullable=col.get("is_nullable", True),
                        is_unique=col.get("is_unique", False),
                        is_generated=col.get("is_generated", False),
                        generated_strategy=col.get("generated_strategy"),
                        length=col.get("length"),
                        precision=col.get("precision"),
                        scale=col.get("scale"),
                        provenance=col_prov,
                        evidence=col.get("evidence", []),
                    ))
                
                # Process relationships
                for rel in model.get("relationships", []):
                    rel_prov = rel.get("provenance", "UNKNOWN")
                    self.db.add(OrmRelationshipEvidence(
                        id=str(uuid.uuid4()),
                        orm_model_id=model_id,
                        source_entity=rel.get("source_entity", ""),
                        target_entity=rel.get("target_entity", ""),
                        relationship_type=rel.get("relationship_type", "MANY_TO_ONE"),
                        source_field=rel.get("source_field", ""),
                        target_field=rel.get("target_field", ""),
                        join_column=rel.get("join_column"),
                        join_table=rel.get("join_table"),
                        mapped_by=rel.get("mapped_by"),
                        cascade=rel.get("cascade", []),
                        fetch_type=rel.get("fetch_type"),
                        orphan_removal=rel.get("orphan_removal", False),
                        provenance=rel_prov,
                        evidence=rel.get("evidence", []),
                    ))
            
            # Process repositories
            for repo in oe.get("repositories", []):
                prov = repo.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_repositories += 1
                elif prov == "INFERRED":
                    inferred_repositories += 1
                else:
                    unknown_repositories += 1
                
                repositories.append({
                    "id": str(uuid.uuid4()),
                    "repository_id": repository_id,
                    "symbol_id": repo.get("symbol_id", ""),
                    "name": repo.get("name", ""),
                    "orm_framework": repo.get("orm_framework", "JPA"),
                    "repository_type": repo.get("repository_type", ""),
                    "entity_name": repo.get("entity_name", ""),
                    "base_interfaces": repo.get("base_interfaces", []),
                    "custom_methods": repo.get("custom_methods", []),
                    "provenance": prov,
                    "evidence": repo.get("evidence", []),
                    "language": repo.get("language"),
                    "file_path": repo.get("file_path"),
                    "line": repo.get("line"),
                    "end_line": repo.get("end_line"),
                })
            
            # Process database clients
            for client in oe.get("database_clients", []):
                prov = client.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_clients += 1
                
                database_clients.append({
                    "id": str(uuid.uuid4()),
                    "repository_id": repository_id,
                    "symbol_id": client.get("symbol_id", ""),
                    "name": client.get("name", ""),
                    "client_type": client.get("client_type", ""),
                    "configuration": client.get("configuration"),
                    "connection_string_present": client.get("connection_string_present", False),
                    "database_engine": client.get("database_engine", "UNKNOWN"),
                    "provenance": prov,
                    "evidence": client.get("evidence", []),
                    "language": client.get("language"),
                    "file_path": client.get("file_path"),
                    "line": client.get("line"),
                    "end_line": client.get("end_line"),
                })
            
            # Process queries
            for query in oe.get("queries", []):
                prov = query.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_queries += 1
                
                queries.append({
                    "id": str(uuid.uuid4()),
                    "repository_id": repository_id,
                    "symbol_id": query.get("symbol_id", ""),
                    "operation_type": query.get("operation_type", ""),
                    "entity_name": query.get("entity_name"),
                    "method_name": query.get("method_name", ""),
                    "query_text": query.get("query_text"),
                    "parameters": query.get("parameters", []),
                    "provenance": prov,
                    "evidence": query.get("evidence", []),
                    "language": query.get("language"),
                    "file_path": query.get("file_path"),
                    "line": query.get("line"),
                    "end_line": query.get("end_line"),
                })
            
            # Process raw SQL
            for sql in oe.get("raw_sql", []):
                prov = sql.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_raw_sql += 1
                
                raw_sql.append({
                    "id": str(uuid.uuid4()),
                    "repository_id": repository_id,
                    "symbol_id": sql.get("symbol_id", ""),
                    "query_type": sql.get("query_type", ""),
                    "query_text": sql.get("query_text"),
                    "parameters": sql.get("parameters", []),
                    "is_parameterized": sql.get("is_parameterized", True),
                    "provenance": prov,
                    "evidence": sql.get("evidence", []),
                    "language": sql.get("language"),
                    "file_path": sql.get("file_path"),
                    "line": sql.get("line"),
                    "end_line": sql.get("end_line"),
                })
            
            # Process database engines
            for engine in oe.get("database_engines", []):
                prov = engine.get("provenance", "UNKNOWN")
                if prov == "VERIFIED":
                    verified_engines += 1
                
                database_engines.append({
                    "id": str(uuid.uuid4()),
                    "repository_id": repository_id,
                    "engine": engine.get("engine", "UNKNOWN"),
                    "datasource_symbol_id": engine.get("datasource_symbol_id"),
                    "connection_properties": engine.get("connection_properties", []),
                    "dialect_class": engine.get("dialect_class"),
                    "driver_class": engine.get("driver_class"),
                    "provenance": prov,
                    "evidence": engine.get("evidence", []),
                })
        
        # Bulk insert all evidence
        try:
            # Insert models
            for model in models:
                self.db.add(OrmModelEvidence(
                    id=model["id"],
                    repository_id=model["repository_id"],
                    symbol_id=model["symbol_id"],
                    name=model["name"],
                    orm_framework=model["orm_framework"],
                    table_name=model["table_name"],
                    schema_name=model["schema_name"],
                    primary_keys=model["primary_keys"],
                    indexes=model["indexes"],
                    provenance=model["provenance"],
                    evidence=model["evidence"],
                    language=model["language"],
                    file_path=model["file_path"],
                    line=model["line"],
                    end_line=model["end_line"],
                ))
            
            # Insert repositories
            for repo in repositories:
                self.db.add(RepositoryEvidence(
                    id=repo["id"],
                    repository_id=repo["repository_id"],
                    symbol_id=repo["symbol_id"],
                    name=repo["name"],
                    orm_framework=repo["orm_framework"],
                    repository_type=repo["repository_type"],
                    entity_name=repo["entity_name"],
                    base_interfaces=repo["base_interfaces"],
                    custom_methods=repo["custom_methods"],
                    provenance=repo["provenance"],
                    evidence=repo["evidence"],
                    language=repo["language"],
                    file_path=repo["file_path"],
                    line=repo["line"],
                    end_line=repo["end_line"],
                ))
            
            # Insert database clients
            for client in database_clients:
                self.db.add(DatabaseClientEvidence(
                    id=client["id"],
                    repository_id=client["repository_id"],
                    symbol_id=client["symbol_id"],
                    name=client["name"],
                    client_type=client["client_type"],
                    configuration=client["configuration"],
                    connection_string_present=client["connection_string_present"],
                    database_engine=client["database_engine"],
                    provenance=client["provenance"],
                    evidence=client["evidence"],
                    language=client["language"],
                    file_path=client["file_path"],
                    line=client["line"],
                    end_line=client["end_line"],
                ))
            
            # Insert queries
            for query in queries:
                self.db.add(OrmQueryEvidence(
                    id=query["id"],
                    repository_id=query["repository_id"],
                    symbol_id=query["symbol_id"],
                    operation_type=query["operation_type"],
                    entity_name=query["entity_name"],
                    method_name=query["method_name"],
                    query_text=query["query_text"],
                    parameters=query["parameters"],
                    provenance=query["provenance"],
                    evidence=query["evidence"],
                    language=query["language"],
                    file_path=query["file_path"],
                    line=query["line"],
                    end_line=query["end_line"],
                ))
            
            # Insert raw SQL
            for sql in raw_sql:
                self.db.add(RawSqlEvidence(
                    id=sql["id"],
                    repository_id=sql["repository_id"],
                    symbol_id=sql["symbol_id"],
                    query_type=sql["query_type"],
                    query_text=sql["query_text"],
                    parameters=sql["parameters"],
                    is_parameterized=sql["is_parameterized"],
                    provenance=sql["provenance"],
                    evidence=sql["evidence"],
                    language=sql["language"],
                    file_path=sql["file_path"],
                    line=sql["line"],
                    end_line=sql["end_line"],
                ))
            
            # Insert database engines
            for engine in database_engines:
                self.db.add(DatabaseEngineEvidence(
                    id=engine["id"],
                    repository_id=engine["repository_id"],
                    engine=engine["engine"],
                    datasource_symbol_id=engine["datasource_symbol_id"],
                    connection_properties=engine["connection_properties"],
                    dialect_class=engine["dialect_class"],
                    driver_class=engine["driver_class"],
                    provenance=engine["provenance"],
                    evidence=engine["evidence"],
                ))
            
            self.db.commit()
            logger.info(f"Persisted ORM evidence for repository {repository_id}: {len(models)} models, {len(repositories)} repos, {len(database_clients)} clients, {len(queries)} queries, {len(raw_sql)} raw SQL, {len(database_engines)} engines")
        except Exception as e:
            logger.error(f"Failed to persist ORM evidence: {e}")
            self.db.rollback()
        
        # Create or update aggregated OrmEvidence
        try:
            from app.db.models.orm_evidence import OrmEvidence, EvidenceStatus
            aggregated = self.db.query(OrmEvidence).filter(OrmEvidence.repository_id == repository_id).first()
            if not aggregated:
                aggregated = OrmEvidence(
                    id=str(uuid.uuid4()),
                    repository_id=repository_id,
                )
                self.db.add(aggregated)
            
            aggregated.models = [m["id"] for m in models]
            aggregated.repositories = [r["id"] for r in repositories]
            aggregated.database_clients = [c["id"] for c in database_clients]
            aggregated.queries = [q["id"] for q in queries]
            aggregated.raw_sql = [s["id"] for s in raw_sql]
            aggregated.database_engines = [e["id"] for e in database_engines]
            aggregated.relationships = []  # Could be populated from relationships
            
            aggregated.verified_models = verified_models
            aggregated.inferred_models = inferred_models
            aggregated.unknown_models = unknown_models
            aggregated.verified_repositories = verified_repositories
            aggregated.inferred_repositories = inferred_repositories
            aggregated.unknown_repositories = unknown_repositories
            aggregated.verified_clients = verified_clients
            aggregated.verified_queries = verified_queries
            aggregated.verified_raw_sql = verified_raw_sql
            aggregated.verified_engines = verified_engines
            
            self.db.commit()
        except Exception as e:
            logger.error(f"Failed to update aggregated ORM evidence: {e}")
            self.db.rollback()

    def finalize_parsing(self, repository: Repository) -> dict:
        total_symbols = self.db.scalar(select(func.count(Symbol.id)).where(Symbol.repository_id == repository.id)) or 0
        repository.total_symbols = total_symbols
        self.db.commit()

        resolved = self.graph_service.resolve_repository_dependencies(repository.id)
        try:
            from app.services.graph_service import enrich_repository_edges
            enrichment_counts = enrich_repository_edges(self.db, repository.id)
            logger.info(f"[SemanticService] Semantic edge enrichment: {enrichment_counts}")
        except Exception as _enrich_err:
            logger.warning(f"[SemanticService] Semantic edge enrichment failed: {_enrich_err}")
            enrichment_counts = {}

        return {
            "total_symbols": total_symbols,
            "resolved_dependencies": resolved,
            "enriched_edges": enrichment_counts,
        }

    # -------------------------------------------------------------------------
    # Sentinel: catch stale Celery queue payloads calling removed/renamed methods
    # -------------------------------------------------------------------------

    def prepare_parsing(self, *args, **kwargs):
        """
        DEPRECATED COMPATIBILITY METHOD

        This method was introduced as a compatibility shim to handle old/stale
        Celery tasks that were serialized into Redis calling 'prepare_parsing'.
        Instead of raising an exception and crashing the pipeline, we log a
        warning and return gracefully.

        If you see this warning frequently, flush the Redis queue:
          celery call app.workers.tasks_admin.flush_stale_queue
        """
        logger.warning(
            "[SemanticService] 'prepare_parsing' called from a STALE task payload. "
            "This is a deprecated compatibility method. To stop seeing this warning, "
            "flush the Redis queue: celery call app.workers.tasks_admin.flush_stale_queue"
        )
        return {"status": "skipped", "message": "Deprecated compatibility method"}
