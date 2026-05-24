import re

with open("apps/api/app/services/semantic_service.py", "r") as f:
    content = f.read()

# Replace parse_repository logic with parse_files_batch
new_method = """    def parse_files_batch(self, repository: Repository, files_to_parse: list[File], repo_root: Path) -> dict:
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

        for idx, file_record in enumerate(files_to_parse):
            try:
                # We only want to parse files that are meant to be parsed
                if file_record.parse_status != "content_extracted" or file_record.file_kind not in {"source", "test", "config", "build", "script"}:
                    continue

                file_path = repo_root / file_record.path

                if not file_path.exists() or not file_path.is_file():
                    file_record.parse_status = "failed: missing_on_disk"
                    failed_files += 1
                    continue

                if is_huge_repo and get_priority(file_record) >= 10:
                    file_record.parse_status = "skipped_low_priority"
                    skipped_files += 1
                    continue

                file_size = file_path.stat().st_size if file_path.exists() else 0
                if file_size > 512 * 1024 or (file_record.line_count and file_record.line_count > 8000):
                    file_record.parse_status = "skipped_large"
                    skipped_files += 1
                    continue

                parser = self._get_parser_for_language(file_record.language)

                if not parser:
                    file_record.parse_status = "parsed"
                    skipped_files += 1
                    continue

                result = parser.parse(file_path)

                if result.get("error"):
                    file_record.parse_status = "failed"
                    failed_files += 1
                    continue

                max_items = 2000
                extracted_symbols = result.get("symbols", [])[:max_items]
                extracted_deps = result.get("dependencies", [])[:max_items]

                for symbol_data in extracted_symbols:
                    symbol = Symbol(
                        repository_id=repository.id,
                        file_id=file_record.id,
                        name=symbol_data["name"][:255],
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

                imports_list = result.get("imports_list", "")
                if imports_list:
                    file_record.imports_list = imports_list[:4000]

            except Exception as _file_parse_err:
                import traceback
                self.db.rollback()
                failed_files += 1
                logger.error(f"[SemanticService] Parser exception for {file_record.path}: {_file_parse_err}")
                try:
                    from sqlalchemy import update
                    self.db.execute(update(File).where(File.id == file_record.id).values(parse_status="failed"))
                    self.db.commit()
                except Exception:
                    self.db.rollback()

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
"""

# I will append this new method and modify `parse_repository` to use `parse_files_batch` inside it
with open("apps/api/app/services/semantic_service.py", "a") as f:
    f.write("\n" + new_method + "\n")

print("Added parse_files_batch to semantic_service")
