"""Hybrid search retriever combining vector and keyword search with RRF."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from supabase import Client

from app.ai.embeddings import EmbeddingError, OllamaEmbeddings
from app.core.config import settings
from app.rag.rerank import RERANK_CANDIDATES, rerank


@dataclass
class SearchResult:
    """Single search result from hybrid search."""
    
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
    rerank_score: float | None = None


class HybridRetriever:
    """Retrieve document chunks using hybrid search (vector + keyword + RRF)."""
    
    def __init__(
        self,
        db: Client,
        embeddings: OllamaEmbeddings | None = None,
        timeout: float = 15.0,
    ) -> None:
        """
        Initialize retriever.
        
        Args:
            db: Supabase client
            embeddings: Ollama embeddings client (creates one if None)
            timeout: Embedding request timeout in seconds (default 15s for search)
        """
        self.db = db
        self._owns_embeddings = embeddings is None
        self.embeddings = embeddings or OllamaEmbeddings()
        self.timeout = timeout
        # Override timeout for search queries
        self.embeddings.client.timeout = timeout

    def close(self) -> None:
        """Close the embedding client when this retriever created it."""
        if self._owns_embeddings:
            self.embeddings.close()
    
    def search(
        self,
        query: str,
        project_ids: list[UUID] | None = None,
        document_ids: list[UUID] | None = None,
        limit: int = 10,
        candidate_count: int = 40,
        query_embedding: list[float] | None = None,
        rerank: bool = True,
    ) -> list[SearchResult]:
        """
        Execute hybrid search.
        
        Args:
            query: Search query text
            project_ids: Optional list of project UUIDs to filter
            document_ids: Optional list of document UUIDs to filter
            limit: Maximum results to return (1-20)
            candidate_count: Candidate pool size for each search type (1-100)
            query_embedding: Optional pre-computed query embedding (saves re-embedding)
            rerank: Whether to rerank results (default True)
        
        Returns:
            List of search results sorted by RRF score (or rerank score if rerank=True)
            
        Raises:
            EmbeddingError: If embedding generation fails
        """
        # Generate or use provided embedding
        if query_embedding is None:
            # Prepend search prefix before embedding
            prefixed_query = f"search_query: {query}"
            query_embedding = self.embeddings.embed_batch([prefixed_query])[0]
        
        # Convert UUIDs to strings for RPC call
        project_id_strs = (
            [str(pid) for pid in project_ids]
            if project_ids is not None
            else None
        )
        document_id_strs = (
            [str(did) for did in document_ids]
            if document_ids is not None
            else None
        )
        
        # Determine match count based on reranking
        if rerank and settings.RERANK_ENABLED:
            match_count = RERANK_CANDIDATES
        else:
            match_count = limit
        
        # Call hybrid search RPC
        response = self.db.rpc(
            "hybrid_search_chunks",
            {
                "p_query_text": query,
                "p_query_embedding": query_embedding,
                "p_project_ids": project_id_strs,
                "p_document_ids": document_id_strs,
                "p_match_count": match_count,
                "p_candidate_count": candidate_count,
            },
        ).execute()
        
        # Parse results
        results = []
        for row in response.data:
            results.append(
                SearchResult(
                    chunk_id=row["chunk_id"],
                    document_id=row["document_id"],
                    version_id=row["version_id"],
                    project_id=row["project_id"],
                    project_name=row["project_name"],
                    document_title=row["document_title"],
                    filename=row["filename"],
                    heading_path=row["heading_path"],
                    page_number=row["page_number"],
                    chunk_index=row["chunk_index"],
                    content=row["content"],
                    metadata=row["metadata"],
                    vector_rank=row["vector_rank"],
                    keyword_rank=row["keyword_rank"],
                    rrf_score=row["rrf_score"],
                )
            )

        if rerank and settings.RERANK_ENABLED:
            from app.rag.rerank import rerank as rerank_results
            results = rerank_results(query, results)[:limit]

        return results
