"""Enhanced retrieval with FlashRank reranking and relevance filtering."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from flashrank import Ranker, RerankRequest
from supabase import Client

from app.ai.embeddings import EmbeddingError, OllamaEmbeddings
from app.core.config import settings
from app.rag.retrievers.hybrid import HybridRetriever, SearchResult

logger = logging.getLogger(__name__)


@dataclass
class RerankedResult:
    """Search result with FlashRank score."""
    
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
    
    # Reranking score
    flashrank_score: float
    original_index: int  # Position in retrieved list (for citation numbering)
    
    @classmethod
    def from_search_result(
        cls, 
        result: SearchResult, 
        flashrank_score: float,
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
            flashrank_score=flashrank_score,
            original_index=original_index,
        )


class EnhancedRetriever:
    """Retriever with FlashRank reranking and multi-project support."""
    
    def __init__(
        self,
        db: Client,
        embeddings: OllamaEmbeddings | None = None,
        ranker: Ranker | None = None,
    ) -> None:
        """
        Initialize enhanced retriever.
        
        Args:
            db: Supabase client (sync)
            embeddings: Ollama embeddings client
            ranker: FlashRank ranker (creates if None)
        """
        self.db = db
        self.hybrid_retriever = HybridRetriever(db, embeddings)
        self._owns_ranker = ranker is None
        self.ranker = ranker or Ranker(model_name=settings.FLASHRANK_MODEL)
    
    def close(self) -> None:
        """Clean up resources."""
        self.hybrid_retriever.close()
    
    async def retrieve_and_rerank(
        self,
        query: str,
        project_ids: list[str] | None = None,
        limit: int = 5,
    ) -> list[RerankedResult]:
        """
        Retrieve chunks and rerank with FlashRank.
        
        Strategy:
        - Single project: One hybrid search
        - Multiple projects: Search each project separately for balance
        - Apply candidate caps to prevent overwhelming reranker
        - Rerank combined results with FlashRank
        
        Args:
            query: User query
            project_ids: Project UUIDs to search (None = all active projects)
            limit: Final result limit after reranking
        
        Returns:
            Reranked results with flashrank_score, in descending score order
            
        Behavior with many projects:
        - With 10 projects, RAG_CHUNKS_PER_PROJECT=10: Retrieves 100 candidates
        - RAG_MAX_TOTAL_CANDIDATES=50: Truncates to first 50 by RRF score
        - Reranks those 50, returns top 'limit'
        - Project order affects truncation - projects retrieved first get priority
        
        Note: Uses sync Supabase client via asyncio.to_thread for I/O
        """
        if project_ids is None or len(project_ids) == 0:
            # All active projects - load them first
            project_ids = await self._get_active_project_ids()
        
        if len(project_ids) == 0:
            logger.info("retrieve_no_projects_found", extra={"query_length": len(query)})
            return []
        
        # Retrieve candidates
        if len(project_ids) == 1:
            candidates = await self._retrieve_single_project(
                query, 
                project_ids[0],
                limit=settings.RAG_MAX_TOTAL_CANDIDATES,
            )
        else:
            candidates = await self._retrieve_multi_project(
                query,
                project_ids,
            )
        
        if not candidates:
            logger.info(
                "retrieve_no_candidates_found",
                extra={"query_length": len(query), "project_count": len(project_ids)},
            )
            return []
        
        # Rerank with FlashRank
        reranked = await self._rerank_chunks(query, candidates)
        
        # Return top limit
        return reranked[:limit]
    
    async def _get_active_project_ids(self) -> list[str]:
        """Load all active project IDs for the current user."""
        # Note: User filtering should happen at caller level
        # This gets all active projects - caller filters by user access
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
        except Exception as e:
            logger.warning("failed_to_load_active_projects", exc_info=True)
            return []
    
    async def _retrieve_single_project(
        self,
        query: str,
        project_id: str,
        limit: int,
    ) -> list[SearchResult]:
        """Retrieve from a single project."""
        def _search():
            return self.hybrid_retriever.search(
                query,
                project_ids=[project_id],
                limit=limit,
                candidate_count=limit * 2,  # Hybrid search candidates
            )
        
        try:
            results = await asyncio.to_thread(_search)
            logger.info(
                "retrieve_single_project_success",
                extra={
                    "project_id": project_id,
                    "query_length": len(query),
                    "result_count": len(results),
                },
            )
            return results
        except EmbeddingError as e:
            logger.error("retrieve_embedding_failed", exc_info=True)
            raise
    
    async def _retrieve_multi_project(
        self,
        query: str,
        project_ids: list[str],
    ) -> list[SearchResult]:
        """
        Retrieve from multiple projects with balanced allocation.
        
        Embeds query once, then searches each project separately to prevent
        one project from crowding out others. Respects concurrency and total caps.
        """
        chunks_per_project = settings.RAG_CHUNKS_PER_PROJECT
        max_total = settings.RAG_MAX_TOTAL_CANDIDATES
        max_concurrent = settings.RAG_PROJECT_CONCURRENCY
        
        # Embed query once
        def _embed():
            prefixed_query = f"search_query: {query}"
            return self.hybrid_retriever.embeddings.embed_batch([prefixed_query])[0]
        
        try:
            query_embedding = await asyncio.to_thread(_embed)
        except EmbeddingError as e:
            logger.error("multi_project_embedding_failed", exc_info=True)
            raise
        
        # Search each project
        async def _search_project(pid: str) -> list[SearchResult]:
            def _search():
                # Use pre-computed embedding by passing to RPC directly
                # For now, hybrid_retriever.search generates new embedding
                # TODO: Optimize to reuse embedding
                return self.hybrid_retriever.search(
                    query,
                    project_ids=[pid],
                    limit=chunks_per_project,
                    candidate_count=chunks_per_project * 2,
                )
            return await asyncio.to_thread(_search)
        
        # Limit concurrency with semaphore
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def _search_with_limit(pid: str) -> list[SearchResult]:
            async with semaphore:
                return await _search_project(pid)
        
        # Execute searches
        tasks = [_search_with_limit(pid) for pid in project_ids]
        results_per_project = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Collect successful results
        all_candidates: list[SearchResult] = []
        failed_projects = 0
        
        for pid, result in zip(project_ids, results_per_project):
            if isinstance(result, Exception):
                logger.warning(
                    "multi_project_search_failed_for_project",
                    extra={"project_id": pid},
                    exc_info=result,
                )
                failed_projects += 1
            else:
                all_candidates.extend(result)
        
        logger.info(
            "retrieve_multi_project_complete",
            extra={
                "query_length": len(query),
                "project_count": len(project_ids),
                "failed_count": failed_projects,
                "total_candidates": len(all_candidates),
            },
        )
        
        # Round-robin selection: take top N from each project in turn
        # This ensures every project is represented, not just the highest RRF scores
        truncated = self._round_robin_truncate(all_candidates, max_total)
        
        if len(all_candidates) > max_total:
            logger.info(
                "candidates_truncated",
                extra={
                    "original_count": len(all_candidates),
                    "truncated_to": max_total,
                },
            )
        
        return truncated
    
    def _round_robin_truncate(
        self,
        candidates: list[SearchResult],
        max_total: int,
    ) -> list[SearchResult]:
        """
        Truncate candidates using round-robin selection by project.
        
        Takes top-ranked candidate from each project in turn until reaching max_total.
        Ensures all projects are represented even with many candidates.
        
        Args:
            candidates: All retrieved candidates
            max_total: Maximum candidates to keep
            
        Returns:
            Truncated list with balanced project representation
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
                if by_project[pid]:
                    selected.append(by_project[pid].pop(0))
                    any_added = True
                    if len(selected) >= max_total:
                        break
                project_idx = (project_idx + 1) % len(project_ids)
            
            # Stop if no project has candidates left
            if not any_added:
                break
        
        return selected
    
    async def _rerank_chunks(
        self,
        query: str,
        candidates: list[SearchResult],
    ) -> list[RerankedResult]:
        """
        Rerank candidates with FlashRank.
        
        Returns results in descending FlashRank score order, preserving
        original_index for citation numbering.
        """
        if not candidates:
            return []
        
        # Prepare passages for FlashRank
        # Include project name with content for better ranking context
        passages = [
            {
                "id": i,
                "text": f"Project: {c.project_name}\n{c.content}",
                "meta": {"original_index": i},
            }
            for i, c in enumerate(candidates)
        ]
        
        # Rerank (CPU-bound, run in thread)
        def _rerank():
            rerank_request = RerankRequest(query=query, passages=passages)
            return self.ranker.rerank(rerank_request)
        
        reranked_passages = await asyncio.to_thread(_rerank)
        
        # Build RerankedResult objects
        reranked_results: list[RerankedResult] = []
        for passage in reranked_passages:
            original_idx = passage["meta"]["original_index"]
            original_result = candidates[original_idx]
            
            reranked_results.append(
                RerankedResult.from_search_result(
                    original_result,
                    flashrank_score=passage["score"],
                    original_index=original_idx,
                )
            )
        
        # Log scores for tuning (no document content)
        logger.info(
            "flashrank_scores_logged",
            extra={
                "query_length": len(query),
                "result_count": len(reranked_results),
                "scores": [
                    {
                        "flashrank_score": r.flashrank_score,
                        "rrf_score": r.rrf_score,
                        "project_id": r.project_id,
                        "document_id": r.document_id,
                        "chunk_id": r.chunk_id,
                    }
                    for r in reranked_results
                ],
            },
        )
        
        return reranked_results


async def filter_by_relevance(
    chunks: list[RerankedResult],
    cutoff: float | None = None,
) -> list[RerankedResult]:
    """
    Filter chunks by FlashRank score threshold.
    
    Args:
        chunks: Reranked results
        cutoff: Minimum FlashRank score (uses config default if None)
    
    Returns:
        Chunks above threshold, in original order
    """
    threshold = cutoff if cutoff is not None else settings.FLASHRANK_RELEVANCE_CUTOFF
    
    relevant = [c for c in chunks if c.flashrank_score >= threshold]
    
    logger.info(
        "relevance_filter_applied",
        extra={
            "input_count": len(chunks),
            "output_count": len(relevant),
            "cutoff": threshold,
            "dropped_count": len(chunks) - len(relevant),
        },
    )
    
    return relevant
