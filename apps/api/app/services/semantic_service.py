from pathlib import Path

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
            File.parse_status == "content_extracted",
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
        
        is_huge_repo = getattr(repository, 'repo_tier', '') == 'huge' or len(files_to_parse) > 15000

        # BOUNDARY: Hard cap on maximum files to deep-parse to prevent infinite CPU/Memory consumption
        MAX_PARSE_FILES = 10000
        if is_huge_repo and len(files_to_parse) > MAX_PARSE_FILES:
            skipped_excess = len(files_to_parse) - MAX_PARSE_FILES
            logger.warning(f"[SemanticService] Repository {repository.id} is huge. Capping parsed files to {MAX_PARSE_FILES}. Skipping {skipped_excess} files.")
            
            # Mark the excess as skipped right away
            excess_files = files_to_parse[MAX_PARSE_FILES:]
            for f in excess_files:
                f.parse_status = "skipped_huge_repo_cap"
            
            files_to_parse = files_to_parse[:MAX_PARSE_FILES]
            self.db.commit()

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

                # HUGE REPO OPTIMIZATION: Skip deep AST parsing for low-priority files in massive repositories
                if is_huge_repo and get_priority(file_record) >= 10:
                    file_record.parse_status = "skipped_low_priority"
                    skipped_files += 1
                    continue

                # PREVENT PATHOLOGICAL SLOWDOWNS: Skip massive files (e.g. bundled/vendor JS, heavy auto-generated code)
                file_size = file_path.stat().st_size
                if file_size > 512 * 1024 or (file_record.line_count and file_record.line_count > 8000):
                    file_record.parse_status = "skipped_large"
                    skipped_files += 1
                    continue

                parser = self._get_parser_for_language(file_record.language)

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

                # BOUNDARY: Limit maximum extracted symbols/edges to prevent ORM / Session bloat
                max_items = 2000
                extracted_symbols = result.get("symbols", [])[:max_items]
                extracted_deps = result.get("dependencies", [])[:max_items]

                for symbol_data in extracted_symbols:
                    symbol = Symbol(
                        repository_id=repository.id,
                        file_id=file_record.id,
                        name=symbol_data["name"][:255],  # ensure safe length
                        symbol_type=symbol_data["symbol_type"],
                        signature=str(symbol_data.get("signature"))[:1000] if symbol_data.get("signature") else None,
                        start_line=symbol_data.get("start_line", 0),
                        end_line=symbol_data.get("end_line", 0),
                        summary=str(symbol_data.get("summary"))[:2000] if symbol_data.get("summary") else None,
                    )
                    self.db.add(symbol)
                    total_symbols += 1

                for dep_data in extracted_deps:
                    edge = DependencyEdge(
                        repository_id=repository.id,
                        source_file_id=file_record.id,
                        target_file_id=None,
                        edge_type=dep_data["edge_type"],
                        source_ref=str(dep_data.get("source_ref"))[:255] if dep_data.get("source_ref") else None,
                        target_ref=str(dep_data.get("target_ref"))[:255] if dep_data.get("target_ref") else None,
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
                # NON-FATAL: parser crash or DB flush error on this file — mark it and continue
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

        # NOTE: enrich_repository_edges is NOT called here — it runs inside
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
            if "/" not in path_str: return 0
            if basename in {"package.json", "pyproject.toml", "cargo.toml", "pom.xml", "build.gradle", "dockerfile", "main.ts", "app.py"}: return 0
            if any(x in path_str for x in {"/docs/", "/tests/", "/examples/", "/fixtures/", "/generated/", "/vendor/", "/dist/"}): return 10
            return 5

        is_huge_repo = getattr(repository, 'repo_tier', '') == 'huge'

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
                if file_record.parse_status != "content_extracted" or file_record.file_kind not in {"source", "test", "config", "build", "script"}:
                    return {"status": "skipped", "reason": "not_parseable"}

                file_path = repo_root / file_record.path
                if not file_path.exists() or not file_path.is_file():
                    return {"status": "failed", "reason": "missing_on_disk"}

                if is_huge_repo and get_priority(file_record) >= 10:
                    return {"status": "skipped_low_priority"}

                file_size = file_path.stat().st_size if file_path.exists() else 0
                if file_size > 512 * 1024 or (file_record.line_count and file_record.line_count > 8000):
                    return {"status": "skipped_large"}

                parser = self._get_parser_for_language(file_record.language)
                if not parser:
                    return {"status": "parsed", "symbols": [], "dependencies": []}

                result = parser.parse(file_path)
                if result.get("error"):
                    return {"status": "failed", "reason": "parser_error"}
                    
                return {"status": "parsed", "result": result}
            except Exception as e:
                return {"status": "failed", "error": str(e)}

        all_symbols = []
        all_edges = []
        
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
                        
                        max_items = 2000
                        extracted_symbols = result.get("symbols", [])[:max_items]
                        extracted_deps = result.get("dependencies", [])[:max_items]

                        for symbol_data in extracted_symbols:
                            all_symbols.append(
                                Symbol(
                                    repository_id=repository.id,
                                    file_id=file_record.id,
                                    name=symbol_data["name"][:255],
                                    symbol_type=symbol_data["symbol_type"],
                                    signature=str(symbol_data.get("signature"))[:1000] if symbol_data.get("signature") else None,
                                    start_line=symbol_data.get("start_line", 0),
                                    end_line=symbol_data.get("end_line", 0),
                                    summary=str(symbol_data.get("summary"))[:2000] if symbol_data.get("summary") else None,
                                )
                            )

                        for dep_data in extracted_deps:
                            all_edges.append(
                                DependencyEdge(
                                    repository_id=repository.id,
                                    source_file_id=file_record.id,
                                    target_file_id=None,
                                    edge_type=dep_data["edge_type"],
                                    source_ref=str(dep_data.get("source_ref"))[:255] if dep_data.get("source_ref") else None,
                                    target_ref=str(dep_data.get("target_ref"))[:255] if dep_data.get("target_ref") else None,
                                )
                            )

                        imports_list = result.get("imports_list", "")
                        if imports_list:
                            file_record.imports_list = imports_list[:4000]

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
        return {
            "parsed_files": parsed_files,
            "failed_files": failed_files,
            "skipped_files": skipped_files,
            "total_symbols": total_symbols,
            "total_dependencies": total_dependencies,
        }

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
