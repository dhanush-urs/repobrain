import re

with open("apps/api/app/services/ingestion_service.py", "r") as f:
    content = f.read()

new_method = """
    def iter_ingest_file_inventory(self, repository: Repository, repo_root: Path):
        repo_id = repository.id
        from typing import Generator

        _ingest_logger.info("[ingest_svc] repo=%s SCAN STARTED repo_root=%s exists=%s", repo_id, repo_root, repo_root.exists() if repo_root else False)
        if not repo_root or not repo_root.exists():
            raise ValueError(f"repo_root does not exist: {repo_root}")

        import os as _os
        raw_count = sum(len(files) for _, _, files in _os.walk(str(repo_root)))
        _ingest_logger.info("[ingest_svc] repo=%s RAW FILE COUNT (os.walk) = %d", repo_id, raw_count)

        total_files = 0
        error_files = 0
        inserted = 0
        _BATCH = 500
        batch: list[File] = []

        self.db.query(File).filter(File.repository_id == repo_id).delete()
        self.db.commit()

        for path in iter_repo_files(repo_root):
            try:
                if not path.is_file(): continue
                relative_path = path.relative_to(repo_root)
                relative_path_str = str(relative_path)
                suffix = path.suffix.lower() or None
                file_meta = classify_file(relative_path, repo_root=repo_root)
                is_text = is_probably_text_file(path)
                language = None
                text = ""
                line_count = 0

                if is_text:
                    language = detect_file_language(relative_path)
                    text = safe_read_text(path)
                    line_count = count_lines(text) if text else 0

                should_parse = (
                    (file_meta["file_kind"] in {"source", "test", "config", "build", "script", "doc", "markup", "style", "data"} or is_text)
                    and not file_meta["is_vendor"] and not file_meta["is_generated"]
                )

                if file_meta["file_kind"] == "asset" and not is_text:
                    parse_status = "metadata_only"
                elif should_parse:
                    parse_status = "content_extracted"
                else:
                    parse_status = "discovered"

                try:
                    size_bytes = path.stat().st_size
                except OSError:
                    size_bytes = 0

                try:
                    checksum = sha256_file(path)
                except Exception:
                    checksum = None

                ingest_hints = None
                if file_meta["file_kind"] in {"build", "config"} or path.name in _CONFIG_HINTS:
                    ingest_hints = _ingest_framework_hints(path, text if is_text else None)

                file_obj = File(
                    repository_id=repo_id,
                    path=relative_path_str,
                    content=text or None,
                    language=language,
                    extension=suffix,
                    file_kind=file_meta["file_kind"],
                    size_bytes=size_bytes,
                    line_count=line_count,
                    is_generated=file_meta["is_generated"],
                    is_test=file_meta["is_test"],
                    is_config=file_meta["is_config"],
                    is_doc=file_meta["is_doc"],
                    is_vendor=file_meta["is_vendor"],
                    parse_status=parse_status,
                    checksum=checksum,
                    framework_hints=ingest_hints,
                )
                batch.append(file_obj)
                total_files += 1

                if len(batch) >= _BATCH:
                    try:
                        self.db.add_all(batch)
                        self.db.flush()
                        self.db.commit()
                        inserted += len(batch)
                        _ingest_logger.info("[ingest_svc] repo=%s batch committed (%d files)", repo_id, inserted)
                        yield batch
                    except Exception as bulk_err:
                        self.db.rollback()
                        for row in batch:
                            try:
                                self.db.add(row)
                                self.db.commit()
                                inserted += 1
                                yield [row]
                            except Exception:
                                self.db.rollback()
                    batch = []

            except Exception as e:
                error_files += 1

        if batch:
            try:
                self.db.add_all(batch)
                self.db.flush()
                self.db.commit()
                inserted += len(batch)
                yield batch
            except Exception:
                self.db.rollback()
                for row in batch:
                    try:
                        self.db.add(row)
                        self.db.commit()
                        inserted += 1
                        yield [row]
                    except Exception:
                        self.db.rollback()

        try:
            from sqlalchemy import update as _update
            self.db.execute(_update(Repository).where(Repository.id == repo_id).values(total_files=total_files))
            self.db.commit()
            repository.total_files = total_files
        except Exception as count_err:
            self.db.rollback()
"""

with open("apps/api/app/services/ingestion_service.py", "a") as f:
    f.write("\n" + new_method + "\n")

print("Added iter_ingest_file_inventory to ingestion_service")
