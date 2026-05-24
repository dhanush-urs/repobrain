with open("apps/api/app/services/indexing_healer.py", "r") as f:
    content = f.read()

# We need to move the partial success logic to AFTER the retry logic, so it retries first.

search_block = """            # Check for partial success first — if we have files, don't mark failed
            partial = self._check_partial_success(repository)
            if partial["has_content"]:
                self._apply_partial_success(repository, job, partial, clean_msg)
                self.db.commit()
                return {
                    "action": "partial_success",
                    "failure_type": failure_type,
                    "retry_count": repository.retry_count,
                    "message": clean_msg,
                    "files": partial["file_count"],
                    "chunks": partial["chunk_count"],
                }

            # Terminal failures — don't retry"""

replacement_block = """            # Terminal failures — don't retry"""

content = content.replace(search_block, replacement_block)

search_block2 = """            # Retry limit check
            current_retries = repository.retry_count or 0
            if current_retries >= MAX_RETRIES:
                logger.warning(
                    "[Healer] repo=%s exhausted retries (%d/%d)",
                    repository.id, current_retries, MAX_RETRIES,
                )
                self._mark_terminal(repository, job, f"Max retries ({MAX_RETRIES}) exhausted. Last error: {clean_msg}", failure_type)
                self.db.commit()
                return {
                    "action": "exhausted",
                    "failure_type": failure_type,
                    "retry_count": current_retries,
                    "message": f"Max retries exhausted. {clean_msg}",
                }"""

replacement_block2 = """            # Retry limit check
            current_retries = repository.retry_count or 0
            if current_retries >= MAX_RETRIES:
                logger.warning(
                    "[Healer] repo=%s exhausted retries (%d/%d)",
                    repository.id, current_retries, MAX_RETRIES,
                )
                
                # Check for partial success before marking terminal
                partial = self._check_partial_success(repository)
                if partial["has_content"]:
                    self._apply_partial_success(repository, job, partial, "Degraded Mode (Max Retries Exhausted): " + clean_msg)
                    repository.status = "degraded"  # Graceful degradation
                    self.db.commit()
                    return {
                        "action": "degraded",
                        "failure_type": failure_type,
                        "retry_count": current_retries,
                        "message": "Degraded Mode. " + clean_msg,
                        "files": partial["file_count"],
                        "chunks": partial["chunk_count"],
                    }
                else:
                    self._mark_terminal(repository, job, f"Max retries ({MAX_RETRIES}) exhausted. Last error: {clean_msg}", failure_type)
                    self.db.commit()
                    return {
                        "action": "exhausted",
                        "failure_type": failure_type,
                        "retry_count": current_retries,
                        "message": f"Max retries exhausted. {clean_msg}",
                    }"""

content = content.replace(search_block2, replacement_block2)

with open("apps/api/app/services/indexing_healer.py", "w") as f:
    f.write(content)

print("Patched indexing_healer.py")
