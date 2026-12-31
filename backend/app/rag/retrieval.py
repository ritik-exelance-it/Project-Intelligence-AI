"""Enhanced retrieval with multi-project support and optional reranking."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from supabase import Client

from app.ai.embeddings import EmbeddingError, OllamaEmbeddings
from app.core.config import settings
from app.core.logging import get_logger
from app.rag.rerank import rerank as rerank_results
from app.rag.retrievers.hybrid import HybridRetriever, SearchResult

logger = get_logger(__name__)


@dataclass
class RerankedResult:
    """Search result with optional rerank score and relevance filtering."""
    
    # Original search result fields
    chunk_id: str
    document_id: str
    version_id: str
    project_id: str
    project_name: str
    document_title: str
    filename: str
    heading_path: str | None
    page_number: int | None
    chunk_index: int
    content: str
    metadata: dict[str, Any]
    vector_rank: int | None
    keyword_rank: int | None
    rrf_score: float
    
    # Reranking score (None if reranking disabled or unavailable)
    rerank_score: float | None
    original_index: int  # Position in retrieved list (for citation numbering)
    
    @classmethod
    def from_search_result(
        cls, 
        result: SearchResult, 
        original_index: int,
    ) -> "RerankedResult":
        """Convert SearchResult to RerankedResult."""
        return cls(
            chunk_id=result.chunk_id,
            document_id=result.document_id,
            version_id=result.version_id,
            project_id=result.project_id,
            project_name=result.project_name,
            document_title=result.document_title,
            filename=result.filename,
            heading_path=result.heading_path,
            page_number=result.page_number,
            chunk_index=result.chunk_index,
            content=result.content,
            metadata=result.metadata,
            vector_rank=result.vector_rank,
            keyword_rank=result.keyword_rank,
            rrf_score=result.rrf_score,
            rerank_score=result.rerank_score,  # From rerank.py if available
            original_index=original_index,
        )


class EnhancedRetriever:
    """Retriever with multi-project support and optional reranking."""
    
    def __init__(
        self,
        db: Client,
        embeddings: OllamaEmbeddings | None = None,
    ) -> None:
        """
        Initialize enhanced retriever.
        
        Args:
            db: Supabase client (sync)
            embeddings: Ollama embeddings client
        """
        self.db = db
        self.hybrid_retriever = HybridRetriever(db, embeddings)
    
    def close(self) -> None:
        """Clean up resources."""
        self.hybrid_retriever.close()
    
    async def retrieve_and_rerank(
        self,
        query: str,
        project_ids: list[str] | None = None,
        limit: int = 5,
        relevance_cutoff: float | None = None,
    ) -> list[RerankedResult]:
        """
        Retrieve chunks with optional reranking and relevance filtering.
        
        Strategy:
        - Embed query once
        - Single project: One hybrid search
        - Multiple projects: Search each project separately for balance
        - Merge results with round-robin truncation
        - Rerank once if enabled (via rerank.py)
        - Apply relevance cutoff
        
        Args:
            query: User query
            project_ids: Project UUIDs to search
                - None = all active projects
                - [] = no projects (returns [])
            limit: Final result limit after filtering
            relevance_cutoff: Min rerank score (falls back to rrf_score if no reranking)
        
        Returns:
            Filtered results with rerank_score (if reranking enabled), 
            in descending score order
            
        Raises:
            ValueError: If project_ids=None and loading active projects fails
            EmbeddingError: If query embedding fails
            ValueError: If all project searches fail
        """
        # Handle empty project list
        if project_ids is not None and len(project_ids) == 0:
            logger.info("retrieve_empty_project_list")
            return []
        
        # Load active projects if needed
        if project_ids is None:
            try:
                project_ids = await self._get_active_project_ids()
            except ValueError:
                # Failed to load - raise the error
                raise
            
            if len(project_ids) == 0:
                # No active projects - return empty, don't raise
                logger.info("retrieve_no_active_projects")
                return []
        
        # Embed query once
        query_embedding = await self._embed_query(query)
        
        # Retrieve from all projects
        if len(project_ids) == 1:
            candidates = await self._retrieve_single_project(
                query, 
                query_embedding,
                project_ids[0],
            )
        else:
            candidates = await self._retrieve_multi_project(
                query,
                query_embedding,
                project_ids,
            )
        
        if not candidates:
            # Zero matches - return empty, don't raise
            logger.info(
                "retrieve_no_matches",
                query_length=len(query),
                project_count=len(project_ids),
            )
            return []
        
        # Rerank once with existing rerank.py
        if settings.RERANK_ENABLED:
            reranked_candidates = await asyncio.to_thread(
                rerank_results, query, candidates
            )
        else:
            reranked_candidates = candidates
        
        # Build RerankedResult objects
        results = [
            RerankedResult.from_search_result(r, i)
            for i, r in enumerate(reranked_candidates)
        ]
        
        # Apply relevance cutoff (use default if not provided)
        cutoff_threshold = (
            relevance_cutoff 
            if relevance_cutoff is not None 
            else settings.RERANK_RELEVANCE_CUTOFF
        )
        results = self._apply_cutoff(results, cutoff_threshold)
        
        # Log scores for tuning (no document content)
        self._log_scores(query, results)
        
        # Return top limit
        return results[:limit]
    
    async def _embed_query(self, query: str) -> list[float]:
        """Embed query once for reuse across all project searches."""
        def _embed():
            prefixed_query = f"search_query: {query}"
            return self.hybrid_retriever.embeddings.embed_batch([prefixed_query])[0]
        
        try:
            return await asyncio.to_thread(_embed)
        except EmbeddingError:
            logger.error("query_embedding_failed", exc_info=True)
            raise
    
    async def _get_active_project_ids(self) -> list[str]:
        """
        Load all active project IDs.
        
        Raises:
            ValueError: If query fails
        """
        def _query():
            result = (
                self.db.table("projects")
                .select("id")
                .eq("status", "active")
                .execute()
            )
            return [row["id"] for row in (result.data or [])]
        
        try:
            return await asyncio.to_thread(_query)
        except Exception:
            logger.error("failed_to_load_active_projects", exc_info=True)
            raise ValueError("Failed to load active projects") from None
    
    async def _retrieve_single_project(
        self,
        query: str,
        query_embedding: list[float],
        project_id: str,
    ) -> list[SearchResult]:
        """Retrieve from a single project using pre-computed embedding."""
        def _search():
            return self.hybrid_retriever.search(
                query,
                project_ids=[project_id],
                limit=settings.RAG_MAX_TOTAL_CANDIDATES,
                candidate_count=settings.RAG_MAX_TOTAL_CANDIDATES * 2,
                query_embedding=query_embedding,
                rerank=False,  # Will rerank after merging all projects
            )
        
        try:
            results = await asyncio.to_thread(_search)
            logger.info(
                "retrieve_single_project_success",
                project_id=project_id,
                query_length=len(query),
                result_count=len(results),
            )
            return results
        except EmbeddingError:
            logger.error("retrieve_embedding_failed", exc_info=True)
            raise
        except Exception:
            logger.error("retrieve_search_failed", project_id=project_id, exc_info=True)
            raise ValueError(f"Search failed for project {project_id}") from None
    
    async def _retrieve_multi_project(
        self,
        query: str,
        query_embedding: list[float],
        project_ids: list[str],
    ) -> list[SearchResult]:
        """
        Retrieve from multiple projects with balanced allocation.
        
        Uses pre-computed query_embedding for all searches.
        Searches projects concurrently with limits.
        Merges with round-robin truncation.
        
        Raises:
            ValueError: If all project searches fail
        """
        chunks_per_project = settings.RAG_CHUNKS_PER_PROJECT
        max_total = settings.RAG_MAX_TOTAL_CANDIDATES
        max_concurrent = settings.RAG_PROJECT_CONCURRENCY
        
        # Search each project concurrently
        async def _search_project(pid: str) -> tuple[str, list[SearchResult] | None]:
            def _search():
                return self.hybrid_retriever.search(
                    query,
                    project_ids=[pid],
                    limit=chunks_per_project,
                    candidate_count=chunks_per_project * 2,
                    query_embedding=query_embedding,
                    rerank=False,  # Will rerank after merging all projects
                )
            
            try:
                results = await asyncio.to_thread(_search)
                return (pid, results)
            except Exception:
                logger.warning("project_search_failed", project_id=pid, exc_info=True)
                return (pid, None)
        
        # Execute searches with concurrency limit
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def _bounded_search(pid: str):
            async with semaphore:
                return await _search_project(pid)
        
        search_results = await asyncio.gather(
            *[_bounded_search(pid) for pid in project_ids]
        )
        
        # Collect successful results
        all_candidates: list[SearchResult] = []
        failed_count = 0
        
        for pid, result in search_results:
            if result is None:
                failed_count += 1
            else:
                all_candidates.extend(result)
        
        # Only raise if ALL searches failed (not just zero matches)
        if failed_count == len(project_ids):
            raise ValueError(f"All {len(project_ids)} project searches failed")
        
        logger.info(
            "retrieve_multi_project_complete",
            query_length=len(query),
            project_count=len(project_ids),
            failed_count=failed_count,
            total_candidates=len(all_candidates),
        )
        
        # Always round-robin interleave by rank for balanced representation
        # This ensures top 5 aren't all from one project
        interleaved = self._round_robin_interleave(all_candidates)
        
        # Then truncate if over cap
        if len(interleaved) > max_total:
            truncated = interleaved[:max_total]
            logger.info(
                "candidates_truncated",
                original_count=len(interleaved),
                truncated_to=max_total,
            )
        else:
            truncated = interleaved
        
        return truncated
    
    def _round_robin_interleave(
        self,
        candidates: list[SearchResult],
    ) -> list[SearchResult]:
        """
        Interleave candidates round-robin by project rank.
        
        Always interleaves to ensure balanced representation,
        so top 5 aren't all from one project.
        """
        if len(candidates) <= 1:
            return candidates
        
        # Group by project, keeping original RRF order within each project
        by_project: dict[str, list[SearchResult]] = {}
        for candidate in candidates:
            pid = candidate.project_id
            if pid not in by_project:
                by_project[pid] = []
            by_project[pid].append(candidate)
        
        # Sort each project's candidates by RRF score
        for pid in by_project:
            by_project[pid].sort(key=lambda c: c.rrf_score, reverse=True)
        
        # Round-robin selection
        interleaved: list[SearchResult] = []
        project_ids = list(by_project.keys())
        
        # Keep rotating until all candidates are taken
        while any(by_project.values()):
            for pid in project_ids:
                if by_project[pid]:
                    interleaved.append(by_project[pid].pop(0))
        
        return interleaved
    
    def _round_robin_truncate(
        self,
        candidates: list[SearchResult],
        max_total: int,
    ) -> list[SearchResult]:
        """
        Truncate candidates with round-robin project selection.
        
        DEPRECATED: Use _round_robin_interleave instead.
        Kept for compatibility but no longer used.
        """
        if len(candidates) <= max_total:
            return candidates
        
        # Group by project, keeping original RRF order within each project
        by_project: dict[str, list[SearchResult]] = {}
        for candidate in candidates:
            pid = candidate.project_id
            if pid not in by_project:
                by_project[pid] = []
            by_project[pid].append(candidate)
        
        # Sort each project's candidates by RRF score
        for pid in by_project:
            by_project[pid].sort(key=lambda c: c.rrf_score, reverse=True)
        
        # Round-robin selection
        selected: list[SearchResult] = []
        project_ids = list(by_project.keys())
        project_idx = 0
        
        while len(selected) < max_total:
            # Rotate through projects
            any_added = False
            for _ in range(len(project_ids)):
                pid = project_ids[project_idx]
                project_idx = (project_idx + 1) % len(project_ids)
                
                if by_project[pid]:
                    selected.append(by_project[pid].pop(0))
                    any_added = True
                    if len(selected) >= max_total:
                        break
            
            # All projects exhausted
            if not any_added:
                break
        
        return selected
    
    def _apply_cutoff(
        self,
        results: list[RerankedResult],
        cutoff: float,
    ) -> list[RerankedResult]:
        """
        Apply relevance cutoff threshold to rerank scores only.
        
        If reranking is disabled or unavailable (no rerank_score),
        returns all results in retrieval order without filtering.
        """
        # Only filter when we have rerank scores
        if not results or results[0].rerank_score is None:
            return results
        
        filtered = []
        for r in results:
            if r.rerank_score is not None and r.rerank_score >= cutoff:
                filtered.append(r)
        
        if len(filtered) < len(results):
            logger.info(
                "results_filtered_by_cutoff",
                original_count=len(results),
                filtered_count=len(filtered),
                cutoff=cutoff,
            )
        
        return filtered
    
    def _log_scores(self, query: str, results: list[RerankedResult]) -> None:
        """Log scores for tuning (no document content)."""
        logger.info(
            "retrieval_scores_logged",
            query_length=len(query),
            result_count=len(results),
            reranking_enabled=settings.RERANK_ENABLED,
            scores=[
                {
                    "rerank_score": r.rerank_score,
                    "rrf_score": r.rrf_score,
                    "project_id": r.project_id,
                    "document_id": r.document_id,
                    "chunk_id": r.chunk_id,
                }
                for r in results
            ],
        )
