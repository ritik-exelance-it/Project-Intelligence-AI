"""Hybrid search endpoint."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from supabase import Client

from app.ai.embeddings import EmbeddingError
from app.api.deps import get_db, get_user
from app.core.logging import get_logger
from app.core.rate_limit import InMemoryRateLimiter
from app.core.security import AuthUser
from app.rag.retrievers.hybrid import HybridRetriever

logger = get_logger(__name__)

router = APIRouter()

# Rate limiter: 60 searches per minute per user
search_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)


class SearchRequest(BaseModel):
    """Search request body."""
    
    query: str = Field(..., min_length=1, max_length=2000)
    project_ids: list[UUID] | None = Field(None, max_length=50)
    document_ids: list[UUID] | None = Field(None, max_length=100)
    limit: int = Field(10, ge=1, le=20)
    
    @field_validator("query")
    @classmethod
    def query_not_empty(cls, v: str) -> str:
        """Ensure query is not just whitespace."""
        if not v.strip():
            raise ValueError("Query cannot be empty")
        return v


class SearchResultResponse(BaseModel):
    """Single search result."""
    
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


class SearchResponse(BaseModel):
    """Search response with results and metadata."""
    
    query: str
    results: list[SearchResultResponse]
    total: int


@router.post("", response_model=SearchResponse)
def search_documents(
    request: SearchRequest,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> SearchResponse:
    """
    Search documents using hybrid search (vector + keyword + RRF).
    
    Returns chunks from current indexed versions of documents in active projects.
    Combines vector similarity and keyword matching using Reciprocal Rank Fusion.
    
    Rate limit: 60 requests per minute per user.
    """
    # Rate limiting
    client_key = current_user.user_id
    retry_after = search_limiter.retry_after(client_key)
    if retry_after is not None:
        logger.warning(
            "search_rate_limit_exceeded",
            user_id=current_user.user_id,
            retry_after=retry_after,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Search rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    
    retriever = HybridRetriever(db, timeout=15.0)
    try:
        # Execute search
        results = retriever.search(
            query=request.query,
            project_ids=request.project_ids,
            document_ids=request.document_ids,
            limit=request.limit,
        )
        
        logger.info(
            "search_executed",
            user_id=current_user.user_id,
            query_length=len(request.query),
            result_count=len(results),
            project_filter=len(request.project_ids) if request.project_ids else 0,
            document_filter=len(request.document_ids) if request.document_ids else 0,
        )
        
        # Convert results to response format
        result_responses = [
            SearchResultResponse(
                chunk_id=r.chunk_id,
                document_id=r.document_id,
                version_id=r.version_id,
                project_id=r.project_id,
                project_name=r.project_name,
                document_title=r.document_title,
                filename=r.filename,
                heading_path=r.heading_path,
                page_number=r.page_number,
                chunk_index=r.chunk_index,
                content=r.content,
                metadata=r.metadata,
                vector_rank=r.vector_rank,
                keyword_rank=r.keyword_rank,
                rrf_score=r.rrf_score,
                rerank_score=r.rerank_score,
            )
            for r in results
        ]
        
        return SearchResponse(
            query=request.query,
            results=result_responses,
            total=len(result_responses),
        )
        
    except EmbeddingError as e:
        logger.error(
            "search_embedding_failed",
            user_id=current_user.user_id,
            error_type=type(e).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Search service temporarily unavailable",
        ) from e
    except Exception as e:
        logger.error(
            "search_database_failed",
            user_id=current_user.user_id,
            error_type=type(e).__name__,
            error_code=getattr(e, "code", None),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Search service temporarily unavailable",
        ) from e
    finally:
        retriever.close()
