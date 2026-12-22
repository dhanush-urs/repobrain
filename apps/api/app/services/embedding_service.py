from pathlib import Path
import re
import logging

logger = logging.getLogger(__name__)

from sqlalchemy import delete, func, select, or_
from sqlalchemy.orm import Session

from app.db.models.embedding_chunk import EmbeddingChunk
from app.db.models.file import File
from app.db.models.repo_snapshot import RepoSnapshot
from app.db.models.repository import Repository
from app.embeddings.chunker import Chunker
from app.embeddings.embedding_engine import LocalEmbeddingEngine
from app.llm.providers import get_embedding_provider, get_chat_provider
from app.utils.path_utils import normalize_repo_snapshot_path


class EmbeddingService:
    def __init__(self, db: Session):
        self.db = db
        self.chunker = Chunker()
        self.provider = get_embedding_provider()
        self._chat_provider = None
        self.local_engine = LocalEmbeddingEngine()

    @property
    def chat_provider(self):
        if self._chat_provider is None:
            self._chat_provider = get_chat_provider()
        return self._chat_provider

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

    def embed_repository(self, repository: Repository) -> dict:
        repo_root = self._get_repo_root(repository)
        if not repo_root:
            raise ValueError("No repository snapshot found")

        # Calculate which files need embedding (new or modified)
        chunk_dates = dict(
            self.db.execute(
                select(EmbeddingChunk.file_id, func.max(EmbeddingChunk.created_at))
                .where(EmbeddingChunk.repository_id == repository.id)
                .group_by(EmbeddingChunk.file_id)
            ).all()
        )

        # Embed files that either made it through parse, or are pure extracted content
        all_files = list(
            self.db.scalars(
                select(File).where(
                    File.repository_id == repository.id,
                    File.parse_status.in_(["parsed", "content_extracted"]),
                )
            ).all()
        )
        
        import datetime
        files = []
        for f in all_files:
            last_embedded = chunk_dates.get(f.id)
            if not last_embedded:
                files.append(f)
            else:
                updated_dt = f.updated_at
                # Handle tzinfo for comparison
                if updated_dt.tzinfo is None and last_embedded.tzinfo is not None:
                    updated_dt = updated_dt.replace(tzinfo=datetime.timezone.utc)
                elif updated_dt.tzinfo is not None and last_embedded.tzinfo is None:
                    last_embedded = last_embedded.replace(tzinfo=datetime.timezone.utc)
                if updated_dt > last_embedded:
                    files.append(f)
                    
        # Delete old chunks for files we are re-embedding
        if files:
            file_ids = [f.id for f in files]
            chunk_size = 500
            for i in range(0, len(file_ids), chunk_size):
                self.db.execute(
                    delete(EmbeddingChunk).where(
                        EmbeddingChunk.repository_id == repository.id,
                        EmbeddingChunk.file_id.in_(file_ids[i:i+chunk_size])
                    )
                )
            self.db.commit()

        def get_priority(f: File) -> int:
            path_str = f.path.lower()
            basename = path_str.split("/")[-1]
            if "/" not in path_str: return 0 # Root files
            if basename in {"package.json", "pyproject.toml", "cargo.toml", "pom.xml", "build.gradle", "dockerfile", "main.ts", "app.py"}: return 0
            if any(x in path_str for x in {"/docs/", "/tests/", "/examples/", "/fixtures/", "/generated/", "/vendor/", "/dist/"}): return 10
            return 5

        files.sort(key=get_priority)

        MAX_EMBED = 5000
        if len(files) > MAX_EMBED:
            logger.warning(f"Capping embedded files from {len(files)} to {MAX_EMBED}")
            files = files[:MAX_EMBED]

        total_chunks = 0
        processed_files = 0
        failed_files = 0
        _COMMIT_BATCH = 100  # commit every N chunks to limit transaction size

        import concurrent.futures
        
        def _process_file(file_record: File) -> tuple[int, list]:
            _EMBEDDABLE_KINDS = {"source", "test", "config", "build", "script", "doc", "markup", "style", "data", "unknown"}
            if file_record.file_kind not in _EMBEDDABLE_KINDS or file_record.is_vendor or file_record.is_generated:
                return 0, []
                
            file_path = repo_root / file_record.path
            if not file_path.exists() or not file_path.is_file():
                return 0, []
                
            try:
                chunks = self.chunker.chunk_file(file_path, display_path=file_record.path)
                if not chunks:
                    return 0, []
                    
                rows = []
                try:
                    contents = [chunk["content"] for chunk in chunks]
                    if hasattr(self.provider, "embed_batch"):
                        vectors = self.provider.embed_batch(contents)
                    else:
                        vectors = [self.provider.embed_text(c) for c in contents]
                    
                    for chunk, vector in zip(chunks, vectors):
                        rows.append(EmbeddingChunk(
                            repository_id=repository.id,
                            file_id=file_record.id,
                            chunk_type=chunk["chunk_type"],
                            content=chunk["content"],
                            symbol_name=chunk.get("symbol_name"),
                            start_line=chunk.get("start_line"),
                            end_line=chunk.get("end_line"),
                            embedding_model=self.provider.model_name,
                            embedding_vector=self.local_engine.serialize(vector),
                        ))
                except Exception as batch_err:
                    logger.warning(f"Batch embed failed for {file_record.path}: {batch_err}")
                    return -1, []
                
                return 1, rows
            except Exception as file_err:
                logger.warning(f"embed_repository: skipped file {file_record.path}: {file_err}")
                return -1, []

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
            future_to_file = {executor.submit(_process_file, f): f for f in files}
            for future in concurrent.futures.as_completed(future_to_file):
                status, new_chunks = future.result()
                if status == 1:
                    processed_files += 1
                    if new_chunks:
                        self.db.add_all(new_chunks)
                        total_chunks += len(new_chunks)
                        if total_chunks % _COMMIT_BATCH == 0:
                            self.db.commit()
                elif status == -1:
                    failed_files += 1

        self.db.commit()

        if failed_files:
            print(f"[INFO] embed_repository: {processed_files} files embedded, {failed_files} skipped")

        return {
            "processed_files": processed_files,
            "total_chunks": total_chunks,
            "embedding_model": self.provider.model_name,
        }

    def semantic_search(
        self,
        repository_id: str,
        query: str,
        top_k: int = 5,
        file_id: str | None = None,
    ) -> list[dict]:
        """
        Semantic search using embedding cosine similarity.
        If file_id is provided, restricts results to that file only (strict file-scoped mode).
        """
        query_vector = self.provider.embed_text(query)

        stmt = (
            select(EmbeddingChunk, File.path)
            .outerjoin(File, File.id == EmbeddingChunk.file_id)
            .where(EmbeddingChunk.repository_id == repository_id)
        )
        if file_id:
            stmt = stmt.where(EmbeddingChunk.file_id == file_id)

        rows = list(self.db.execute(stmt).all())

        scored = []
        for chunk_row, file_path in rows:
            if chunk_row.embedding_model != self.provider.model_name:
                continue
            chunk_vector = self.local_engine.deserialize(chunk_row.embedding_vector)
            if len(query_vector) != len(chunk_vector):
                continue
            score = self.local_engine.cosine_similarity(query_vector, chunk_vector)
            scored.append({
                "chunk_id": chunk_row.id,
                "file_id": chunk_row.file_id,
                "file_path": file_path,
                "score": score,
                "chunk_type": chunk_row.chunk_type,
                "symbol_name": getattr(chunk_row, "symbol_name", None),
                "start_line": chunk_row.start_line,
                "end_line": chunk_row.end_line,
                "snippet": self._get_bounded_preview(chunk_row.content, max_lines=25, query=query)[0],
            })

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    # ── BM25 scoring ─────────────────────────────────────────────────────────

    @staticmethod
    def _bm25_score(query_tokens: list[str], doc: str, k1: float = 1.5, b: float = 0.75,
                    avg_dl: float = 200.0) -> float:
        """
        Lightweight BM25 scoring for a single document.
        No corpus-level IDF — uses term frequency only (suitable for small corpora).
        """
        import math
        doc_lower = doc.lower()
        doc_tokens = re.findall(r"[a-z_][a-z0-9_]*", doc_lower)
        dl = len(doc_tokens)
        if dl == 0:
            return 0.0

        tf_map: dict[str, int] = {}
        for t in doc_tokens:
            tf_map[t] = tf_map.get(t, 0) + 1

        score = 0.0
        for qt in query_tokens:
            tf = tf_map.get(qt, 0)
            if tf == 0:
                continue
            # BM25 TF component
            numerator = tf * (k1 + 1)
            denominator = tf + k1 * (1 - b + b * dl / avg_dl)
            score += numerator / denominator

        return score

    # ── Cross-encoder reranking ───────────────────────────────────────────────

    @staticmethod
    def _cross_encoder_score(query: str, doc: str) -> float:
        """
        Lightweight cross-encoder reranking using token overlap + positional signals.
        No external model required — deterministic and fast.

        Signals:
        1. Token overlap ratio (query tokens in doc)
        2. Exact phrase match bonus
        3. Symbol name match bonus (function/class names)
        4. Position bonus (match near top of doc = more relevant)
        """
        q_lower = query.lower()
        d_lower = doc.lower()

        # Token overlap
        q_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", q_lower))
        d_tokens = set(re.findall(r"[a-z_][a-z0-9_]{2,}", d_lower))
        if not q_tokens:
            return 0.0

        overlap = len(q_tokens & d_tokens) / len(q_tokens)

        # Exact phrase bonus
        phrase_bonus = 0.3 if q_lower in d_lower else 0.0

        # Symbol name bonus — query token appears as a definition name
        symbol_bonus = 0.0
        for qt in q_tokens:
            if re.search(rf"\b(def|class|function|const|let|var)\s+{re.escape(qt)}\b", d_lower):
                symbol_bonus = 0.4
                break

        # Position bonus — match in first 20% of doc
        first_fifth = d_lower[:max(1, len(d_lower) // 5)]
        position_bonus = 0.1 if any(qt in first_fifth for qt in q_tokens) else 0.0

        return min(1.0, overlap * 0.5 + phrase_bonus + symbol_bonus + position_bonus)

    def rerank(self, query: str, results: list[dict], top_k: int = 8) -> list[dict]:
        """
        Rerank retrieval results using BM25 + cross-encoder scores.
        Combines original retrieval score with reranking signal.
        """
        if not results:
            return results

        import re as _re
        q_tokens = _re.findall(r"[a-z_][a-z0-9_]{2,}", query.lower())

        # Compute avg doc length for BM25
        doc_lengths = [len(_re.findall(r"[a-z_][a-z0-9_]*", r.get("snippet", "").lower())) for r in results]
        avg_dl = sum(doc_lengths) / max(len(doc_lengths), 1)

        reranked = []
        for r in results:
            doc = r.get("snippet", "") or r.get("content", "")
            bm25 = self._bm25_score(q_tokens, doc, avg_dl=avg_dl)
            ce = self._cross_encoder_score(query, doc)
            # Combine: original score (40%) + BM25 (30%) + cross-encoder (30%)
            orig = r.get("score", 0.5)
            bm25_norm = min(bm25 / max(len(q_tokens), 1), 1.0)  # normalize BM25
            combined = orig * 0.4 + bm25_norm * 0.3 + ce * 0.3
            reranked.append({**r, "score": round(combined, 4), "bm25": round(bm25_norm, 3), "ce_score": round(ce, 3)})

        reranked.sort(key=lambda x: -x["score"])
        return reranked[:top_k]

    def hybrid_search(
        self,
        repository_id: str,
        query: str,
        top_k: int = 8,
        mode: str = "general",
        file_id: str | None = None,
    ) -> list[dict]:
        """
        Generalized Hybrid Search for ANY repository:
        1. Query Mode Detection (Code vs Natural Language)
        2. Exact Substring Match (Case-sensitive & Insensitive)
        3. Token-level Match boosting (Highest priority for symbols)
        4. Path Matches (Filename priority)
        5. Semantic Matches (Vector fallback - skipped if mode='lexical_only')
        6. Noise Filtering (Exclude lockfiles & vendor)
        7. Compact Snippets (Centered on match)
        """
        is_lexical_only = mode == "lexical_only"
        
        # --- 1. Query Mode Detection ---
        # Don't penalize natural language queries just because they contain the word "class"
        code_keywords = {"import", "from", "async", "await", "export", "def", "function", "var", "let", "const"}
        is_code_query = any(c in query for c in {".", "/", "_", "(", ")", "{", "}", "`", "=", ">", "<"}) or \
                        any(k in query.split() for k in code_keywords)
        
        # --- 2. Noise Filtering Patterns ---
        NOISE_PATTERNS = [
            "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "vendor/", 
            "node_modules/", ".min.js", ".map", "dist/", "build/", ".next/", "__pycache__"
        ]

        def _is_noisy(path: str) -> bool:
            if not path: return False
            p = path.lower()
            return any(n in p for n in NOISE_PATTERNS)

        # --- 3. Exact Substring & Token Search (Highest Priority) ---
        exact_results = []
        if len(query) >= 2:
            exact_stmt = select(File).where(
                File.repository_id == repository_id,
                File.content.ilike(f"%{query}%"),
                File.is_test.is_(False),
            )
            if file_id:
                exact_stmt = exact_stmt.where(File.id == file_id)
            exact_files = list(self.db.scalars(exact_stmt.limit(200)).all())
            if not exact_files:
                fallback_stmt = select(File).where(
                    File.repository_id == repository_id,
                    File.content.ilike(f"%{query}%"),
                )
                if file_id:
                    fallback_stmt = fallback_stmt.where(File.id == file_id)
                exact_files = list(self.db.scalars(fallback_stmt.limit(50)).all())

            # Prioritize non-test/non-doc source files and definition lines
            def _file_priority(f: File) -> tuple:
                pl = (f.path or "").lower()
                is_noise_bucket = (
                    bool(f.is_test)
                    or pl.startswith(("tests/", "test/", "docs/", "docs_src/", "examples/", "example/"))
                    or any(seg in pl for seg in ("/tests/", "/test/", "/docs/", "/docs_src/", "/examples/"))
                    or pl.endswith((".md", ".rst", ".txt"))
                )
                return (1 if is_noise_bucket else 0, len(pl))

            exact_files.sort(key=_file_priority)
            
            import re
            # Token pattern: match the query surrounded by non-word boundaries or starts/ends of lines
            token_pattern = re.compile(rf"(^|[^a-zA-Z0-9_]){re.escape(query)}([^a-zA-Z0-9_]|$)", re.IGNORECASE)
            def_pattern = re.compile(rf"\b(def|async\s+def|class|function|func)\b[^\n]*\b{re.escape(query)}\b|\.{re.escape(query)}\s*=\s*function", re.IGNORECASE)

            for f in exact_files[:20]:
                if _is_noisy(f.path): continue
                
                content = f.content or ""
                snippet, start, end, matched_lines = self._get_compact_snippet(content, query, case_sensitive=(query in content))
                
                # Boost if it's an exact TOKEN match (e.g. variable name) vs just a substring match
                is_token = bool(token_pattern.search(content))
                score = 1.0 if is_token else 0.85
                
                # Case-sensitivity boost
                if query in content:
                    score += 0.05
                # Source-code definition boost over tests/docs
                pl = (f.path or "").lower()
                is_non_src = (
                    bool(f.is_test)
                    or pl.startswith(("tests/", "test/", "docs/", "docs_src/", "examples/", "example/"))
                    or any(seg in pl for seg in ("/tests/", "/test/", "/docs/", "/docs_src/", "/examples/"))
                    or pl.endswith((".md", ".rst", ".txt"))
                )
                if not is_non_src:
                    score += 0.08
                if def_pattern.search(content):
                    score += 0.12

                exact_results.append({
                    "chunk_id": f"token:{f.id}:{start}" if is_token else f"substring:{f.id}:{start}",
                    "file_id": f.id,
                    "file_path": f.path,
                    "score": score,
                    "chunk_type": "token_match" if is_token else "substring_match",
                    "start_line": start,
                    "end_line": end,
                    "matched_lines": matched_lines,
                    "snippet": snippet,
                    "match_type": "exact",
                })


        # --- 4. Semantic Search ---
        semantic = []
        if not is_lexical_only:
            try:
                semantic = self.semantic_search(
                    repository_id, query, top_k=top_k,
                    file_id=file_id,  # pass file_id for scoped search
                )
                filtered_semantic = []
                for r in semantic:
                    if _is_noisy(r.get("file_path")): continue
                    r["match_type"] = "semantic"
                    filtered_semantic.append(r)
                semantic = filtered_semantic
            except Exception as e:
                logger.error(f"semantic_search failed in hybrid_search: {e}")

        # --- 5. Path matches (skip if file_id scoped) ---
        path_rows = []
        if not file_id:
            query_path = query.lower().strip("/")
            if len(query_path) >= 3:
                path_files = list(self.db.scalars(
                    select(File).where(
                        File.repository_id == repository_id,
                        File.path.ilike(f"%{query_path}%")
                    ).limit(5)
                ).all())
                for f in path_files:
                    if _is_noisy(f.path): continue
                    fl = f.path.lower()
                    if fl == query_path:
                        path_score = 1.35
                    elif fl.endswith("/" + query_path) or fl.endswith(query_path):
                        path_score = 1.25
                    else:
                        path_score = 0.95
                    path_rows.append({
                        "chunk_id": f"path:{f.id}",
                        "file_id": f.id,
                        "file_path": f.path,
                        "score": path_score,
                        "chunk_type": "file_path",
                        "start_line": 1,
                        "end_line": min((f.line_count or 20), 20),
                        "snippet": self._get_bounded_preview(f.content or "", max_lines=25, query=query_path)[0],
                        "match_type": "path",
                    })

        # --- 6. Merge & Filter ---
        merged = []
        seen_chunk: set[str] = set()
        seen_loc: set[str] = set()

        # Priority: Exact/Token > Path > Semantic
        # We sort them into a unified list, keeping only the best match per location.
        all_candidates = exact_results + path_rows + semantic
        all_candidates.sort(key=lambda x: x.get("score", 0.0), reverse=True)

        # Identity tokens for strict filtering of semantic noise
        query_words = [t.strip("?.,!:;'\"`").lower() for t in query.split()]
        identity_tokens = [t for t in query_words if len(t) >= 4 and t not in code_keywords]

        for r in all_candidates:
            cid = str(r.get("chunk_id"))
            loc = f"{r.get('file_path')}:{r.get('start_line')}"
            if cid in seen_chunk or loc in seen_loc:
                continue
            
            # Filtering for Semantic Fallback in code mode
            if r.get("match_type") == "semantic" and exact_results and is_code_query:
                snippet_lower = r.get("snippet", "").lower()
                path_lower = r.get("file_path", "").lower()
                has_overlap = any(t in snippet_lower or t in path_lower for t in identity_tokens)
                if not has_overlap and len(identity_tokens) > 2:
                    # Only drop if the query has at least 3 identity tokens and ZERO overlap, 
                    # otherwise semantic might actually be useful (e.g. synonyms)
                    continue

            seen_chunk.add(cid)
            seen_loc.add(loc)
            merged.append(r)

        # 7. Post-Merge Filtering (Noise Suppression)
        final_results = []
        has_high_confidence = any(r.get("score", 0.0) >= 0.85 for r in merged)
        
        for r in merged:
            # Drop low-relevance CODE_WINDOW noise if we have high-quality matches
            if has_high_confidence and r.get("chunk_type") == "code_window" and r.get("score", 0.0) < 0.4:
                continue
            # Drop extreme semantic outliers (mostly hallucinated noise in large indexes)
            if r.get("match_type") == "semantic" and r.get("score", 0.0) < 0.2:
                continue
            final_results.append(r)

        # --- 8. Cross-encoder reranking (preserve exact/path priority over semantic noise) ---
        # If the user queried a single exact-looking identifier token (e.g. RB_NO_MATCH_9F72)
        # and there were 0 exact/path matches, suppress low-similarity semantic neighbors so
        # nonexistent tokens cleanly return an empty result set.
        stripped_q = query.strip()
        is_exact_identifier_token = bool(
            stripped_q and " " not in stripped_q and ("_" in stripped_q or any(c.isdigit() for c in stripped_q))
        )
        if is_exact_identifier_token and not exact_results and not path_rows:
            final_results = [r for r in final_results if r.get("score", 0.0) >= 0.65]

        # Only rerank semantic candidates; exact & path matches stay strictly ranked first
        strong_exact_or_path = [r for r in final_results if r.get("match_type") in ("exact", "path")]
        semantic_only = [r for r in final_results if r.get("match_type") not in ("exact", "path")]
        if strong_exact_or_path:
            strong_exact_or_path.sort(key=lambda x: -x.get("score", 0.0))
            if semantic_only and len(strong_exact_or_path) < top_k:
                try:
                    semantic_only = self.rerank(query, semantic_only, top_k=top_k - len(strong_exact_or_path))
                except Exception:
                    semantic_only = semantic_only[: top_k - len(strong_exact_or_path)]
            return (strong_exact_or_path + semantic_only)[:top_k]

        try:
            final_results = self.rerank(query, final_results, top_k=top_k)
        except Exception:
            final_results = final_results[:top_k]

        return final_results

    def _get_bounded_preview(self, full_text: str, focus_line: int | None = None, radius: int = 8, max_lines: int = 25, query: str | None = None) -> tuple[str, int, int]:
        """Returns a tightly bounded snippet restricted strictly to max_lines.
        If focus_line is provided, centers around it. 
        If focus_line is None but query is provided, tries to find first occurrence.
        Outputs: (preview_text, start_line, end_line)"""
        if not full_text:
            return "", 1, 1
            
        lines = full_text.splitlines()
        total_lines = len(lines)
        
        if total_lines <= max_lines:
            return full_text, 1, total_lines
            
        # Try to find a good focus center if not provided
        if focus_line is None:
            if query and len(query) >= 3:
                q_lower = query.lower()
                for i, line in enumerate(lines):
                    if q_lower in line.lower():
                        focus_line = i + 1
                        break
            
            if focus_line is None:
                # Default to start for very small snippets or middle for semantic chunks
                focus_line = 1 if total_lines < 100 else (total_lines // 2)

        focus_idx = focus_line - 1
        start_idx = max(0, focus_idx - radius)
        # Ensure we capture at least max_lines if possible
        end_idx = min(total_lines, start_idx + max_lines)
        
        # Shift start if we reached bottom but have room at top
        if (end_idx - start_idx) < max_lines:
            start_idx = max(0, end_idx - max_lines)

        snippet = "\n".join(lines[start_idx:end_idx])
        return snippet, start_idx + 1, end_idx

        snippet = "\n".join(lines[start_idx:end_idx])
        return snippet, start_idx + 1, end_idx

    def _get_compact_snippet(self, content: str, query: str, context_lines: int = 7, case_sensitive: bool = True) -> tuple[str, int, int, list[int]]:
        """Extracts a compact snippet centered on the first match, and identifies ALL matching lines."""
        if not content:
            return "", 1, 1, []
        
        lines = content.splitlines()
        match_line_indices = []
        
        query_to_find = query if case_sensitive else query.lower()
        
        for i, line in enumerate(lines):
            line_to_check = line if case_sensitive else line.lower()
            if query_to_find in line_to_check:
                match_line_indices.append(i + 1) # 1-indexed
        
        # Use the new bounded preview helper for exact matches
        focus_line = match_line_indices[0] if match_line_indices else 1
        snippet, start_line, end_line = self._get_bounded_preview(content, focus_line=focus_line, radius=context_lines, max_lines=(context_lines * 2) + 1)
        
        # Identify which of the match_line_indices fall within this window
        # Cap at 5 to avoid highlighting every line when a short query appears on every line
        matched_in_window = [idx for idx in match_line_indices if start_line <= idx <= end_line][:5]
        
        return snippet, start_line, end_line, matched_in_window


    def ask_repo(
        self,
        repository_id: str,
        question: str,
        top_k: int = 5,
    ) -> dict:
        results = self.semantic_search(repository_id, question, top_k=top_k)

        if not results:
            return {
                "answer": (
                    "I could not find compatible embedded code context for this repository. "
                    "If you recently changed EMBEDDING_PROVIDER, re-run the /embed pipeline."
                ),
                "citations": [],
            }

        # Synthesis via Gemini if enabled and available
        from app.core.config import get_settings
        settings = get_settings()
        
        answer = None
        mode = "grounded_template"
        
        if settings.ENABLE_GEMINI and self.chat_provider:
            try:
                context_str = "\n---\n".join(
                    [f"FILE: {r['file_path']}\nCONTENT:\n{r['snippet']}" for r in results]
                )
                system_prompt = (
                    "You are RepoBrain, a technical assistant. Answer the user's question based ONLY on the provided code context. "
                    "Be technical, concise, and accurate. If the answer isn't in the context, say so gracefully."
                )
                user_prompt = f"Question: {question}\n\nContext:\n{context_str}"
                
                synthesis = self.chat_provider.answer(system_prompt, user_prompt)
                if synthesis:
                    answer = synthesis
                    mode = "gemini_synthesis"
            except Exception as e:
                logger.warning(f"Gemini synthesis failed, falling back to grounded template: {e}")

        if not answer:
            answer = self._build_grounded_answer(question, results)

        citations = [
            {
                "file_id": item["file_id"],
                "file_path": item["file_path"],
                "start_line": item["start_line"],
                "end_line": item["end_line"],
                "chunk_id": item["chunk_id"],
            }
            for item in results
        ]

        return {
            "answer": answer,
            "citations": citations,
            "mode": mode,
            "llm_model": self.chat_provider.model_name if mode == "gemini_synthesis" else None,
        }

    def _build_grounded_answer(self, question: str, results: list[dict]) -> str:
        question_lower = question.lower()
        top = results[:3]

        if any(word in question_lower for word in ["auth", "authentication", "login", "signin", "sign in"]):
            intro = "Based on the indexed code, authentication-related logic appears to be concentrated in these files/chunks:"
        elif any(word in question_lower for word in ["route", "api", "endpoint"]):
            intro = "Based on the indexed code, API/route-related logic appears most relevant in these files/chunks:"
        elif any(word in question_lower for word in ["config", "setting", "env"]):
            intro = "Based on the indexed code, configuration-related logic appears most relevant in these files/chunks:"
        else:
            intro = "Based on the most relevant indexed code chunks, the best matching implementation areas are:"

        bullets = []
        for item in top:
            location = item["file_path"] or "unknown file"
            line_info = ""
            if item["start_line"] and item["end_line"]:
                line_info = f" (lines {item['start_line']}-{item['end_line']})"

            snippet_preview = item["snippet"].splitlines()[:3]
            preview = " ".join(line.strip() for line in snippet_preview if line.strip())
            preview = preview[:180]

            bullets.append(f"- {location}{line_info}: {preview}")

        closing = (
            "Use the cited chunks as the primary evidence. "
            "For a stronger answer, ask a narrower question or re-run the embedding pipeline if you switch models."
        )

        return "\n".join([intro, *bullets, closing])

    def list_chunks(
        self,
        repository_id: str,
        file_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[EmbeddingChunk], int]:
        base_stmt = select(EmbeddingChunk).where(EmbeddingChunk.repository_id == repository_id)

        if file_id:
            base_stmt = base_stmt.where(EmbeddingChunk.file_id == file_id)

        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total = self.db.scalar(count_stmt) or 0

        stmt = (
            base_stmt
            .order_by(EmbeddingChunk.created_at.desc())
            .offset(offset)
            .limit(limit)
        )

        items = list(self.db.scalars(stmt).all())
        return items, total

    def embed_single_file(self, repository_id: str, file_id: str) -> None:
        file_row = self.db.scalar(
            select(File).where(
                File.repository_id == repository_id,
                File.id == file_id,
            )
        )

        if not file_row or not file_row.content:
            return

        # Clear previous chunks for this file
        self.db.execute(
            delete(EmbeddingChunk).where(
                EmbeddingChunk.repository_id == repository_id,
                EmbeddingChunk.file_id == file_id,
            )
        )
        self.db.commit()

        # Simple chunking for incremental updates
        chunks = self._simple_chunk_text(file_row.content, max_lines=80, overlap=10)

        for idx, chunk in enumerate(chunks):
            chunk_text = chunk["content"]
            vector = self.provider.embed_text(chunk_text)

            embedding_chunk = EmbeddingChunk(
                repository_id=repository_id,
                file_id=file_id,
                chunk_type="code",
                content=chunk_text,
                start_line=chunk["start_line"],
                end_line=chunk["end_line"],
                embedding_model=self.provider.model_name,
                embedding_vector=self.local_engine.serialize(vector),
            )

            self.db.add(embedding_chunk)

        self.db.commit()

    def _simple_chunk_text(self, content: str, max_lines: int = 80, overlap: int = 10) -> list[dict]:
        lines = content.splitlines()
        chunks = []

        if not lines:
            return []

        start = 0
        while start < len(lines):
            end = min(start + max_lines, len(lines))
            chunk_lines = lines[start:end]

            chunks.append(
                {
                    "content": "\n".join(chunk_lines),
                    "start_line": start + 1,
                    "end_line": end,
                }
            )

            if end >= len(lines):
                break

            start = max(0, end - overlap)

        return chunks
