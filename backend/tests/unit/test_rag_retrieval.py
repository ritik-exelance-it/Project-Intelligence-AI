"""Unit tests for RAG retrieval with FlashRank reranking."""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest

from app.ai.embeddings import EmbeddingError
from app.rag.retrieval import EnhancedRetriever, RerankedResult, filter_by_relevance
from app.rag.retrievers.hybrid import SearchResult


@pytest.fixture
def mock_db():
    """Mock Supabase client."""
    return Mock()


@pytest.fixture
def mock_search_result():
    """Create a sample SearchResult."""
    def _create(
        chunk_id: str | None = None,
        project_id: str | None = None,
        project_name: str = "Test Project",
        rrf_score: float = 0.5,
    ) -> SearchResult:
        return SearchResult(
            chunk_id=chunk_id or str(uuid4()),
            document_id=str(uuid4()),
            version_id=str(uuid4()),
            project_id=project_id or str(uuid4()),
            project_name=project_name,
            document_title="Test Doc",
            filename="test.pdf",
            heading_path="Section 1",
            page_number=1,
            chunk_index=0,
            content="Test content for the chunk",
            metadata={},
            vector_rank=1,
            keyword_rank=1,
            rrf_score=rrf_score,
        )
    return _create


@pytest.fixture
def mock_embeddings():
    """Mock OllamaEmbeddings."""
    embeddings = Mock()
    embeddings.embed_batch.return_value = [[0.1] * 768]
    embeddings.close = Mock()
    return embeddings


@pytest.fixture
def mock_ranker():
    """Mock FlashRank Ranker."""
    ranker = Mock()
    
    def rerank(request):
        # Return passages with descending scores
        return [
            {**p, "score": 0.9 - (i * 0.1), "meta": p.get("meta", {})}
            for i, p in enumerate(request.passages)
        ]
    
    ranker.rerank = rerank
    return ranker


@pytest.mark.asyncio
async def test_reranked_result_from_search_result(mock_search_result):
    """RerankedResult should convert from SearchResult."""
    search_result = mock_search_result()
    
    reranked = RerankedResult.from_search_result(
        search_result,
        flashrank_score=0.85,
        original_index=5,
    )
    
    assert reranked.chunk_id == search_result.chunk_id
    assert reranked.project_name == search_result.project_name
    assert reranked.flashrank_score == 0.85
    assert reranked.original_index == 5
    assert reranked.rrf_score == search_result.rrf_score


@pytest.mark.asyncio
async def test_retrieve_single_project(mock_db, mock_embeddings, mock_ranker, mock_search_result):
    """Single project retrieval should use hybrid search once."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    # Mock hybrid search
    search_results = [
        mock_search_result(project_id="proj1", rrf_score=0.8),
        mock_search_result(project_id="proj1", rrf_score=0.6),
    ]
    
    with patch.object(retriever.hybrid_retriever, "search", return_value=search_results):
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj1"],
            limit=2,
        )
    
    assert len(results) == 2
    assert all(isinstance(r, RerankedResult) for r in results)
    # FlashRank scores should be descending
    assert results[0].flashrank_score >= results[1].flashrank_score
    # Original indices preserved
    assert results[0].original_index in [0, 1]


@pytest.mark.asyncio
async def test_retrieve_multi_project_balanced(mock_db, mock_embeddings, mock_ranker, mock_search_result):
    """Multi-project retrieval should search each project separately."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    # Mock searches return different results per project
    def mock_search(query, project_ids, **kwargs):
        project_id = project_ids[0]
        return [
            mock_search_result(project_id=project_id, project_name=f"Project {project_id[-1]}"),
        ]
    
    with patch.object(retriever.hybrid_retriever, "search", side_effect=mock_search):
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj1", "proj2", "proj3"],
            limit=3,
        )
    
    # Should get results from all projects
    assert len(results) == 3
    project_ids = {r.project_id for r in results}
    assert len(project_ids) == 3  # All 3 projects represented


@pytest.mark.asyncio
async def test_retrieve_no_projects_returns_empty(mock_db, mock_embeddings, mock_ranker):
    """Retrieval with no projects should return empty list."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    results = await retriever.retrieve_and_rerank(
        "test query",
        project_ids=[],
        limit=5,
    )
    
    assert results == []


@pytest.mark.asyncio
async def test_retrieve_no_candidates_returns_empty(mock_db, mock_embeddings, mock_ranker):
    """Retrieval with no candidates should return empty list."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    with patch.object(retriever.hybrid_retriever, "search", return_value=[]):
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj1"],
            limit=5,
        )
    
    assert results == []


@pytest.mark.asyncio
async def test_retrieve_embedding_error_propagates(mock_db, mock_embeddings, mock_ranker):
    """EmbeddingError should propagate from search."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    with patch.object(
        retriever.hybrid_retriever,
        "search",
        side_effect=EmbeddingError("Ollama unavailable"),
    ):
        with pytest.raises(EmbeddingError, match="Ollama unavailable"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=["proj1"],
                limit=5,
            )


@pytest.mark.asyncio
async def test_multi_project_handles_partial_failures(mock_db, mock_embeddings, mock_ranker, mock_search_result):
    """Multi-project retrieval should handle individual project failures."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    # First project succeeds, second fails, third succeeds
    def mock_search(query, project_ids, **kwargs):
        project_id = project_ids[0]
        if project_id == "proj2":
            raise Exception("Search failed")
        return [mock_search_result(project_id=project_id)]
    
    with patch.object(retriever.hybrid_retriever, "search", side_effect=mock_search):
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj1", "proj2", "proj3"],
            limit=3,
        )
    
    # Should have results from proj1 and proj3 only
    assert len(results) == 2
    project_ids = {r.project_id for r in results}
    assert "proj2" not in project_ids


@pytest.mark.asyncio
async def test_filter_by_relevance_default_cutoff():
    """Filter should use config default cutoff."""
    chunks = [
        RerankedResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            version_id=str(uuid4()),
            project_id=str(uuid4()),
            project_name="Test",
            document_title="Test",
            filename="test.pdf",
            heading_path=None,
            page_number=1,
            chunk_index=i,
            content="Test content",
            metadata={},
            vector_rank=1,
            keyword_rank=1,
            rrf_score=0.5,
            flashrank_score=score,
            original_index=i,
        )
        for i, score in enumerate([0.9, 0.6, 0.4, 0.2])
    ]
    
    # Default cutoff is 0.5
    relevant = await filter_by_relevance(chunks)
    
    # Only first two chunks above 0.5
    assert len(relevant) == 2
    assert all(c.flashrank_score >= 0.5 for c in relevant)


@pytest.mark.asyncio
async def test_filter_by_relevance_custom_cutoff():
    """Filter should use provided cutoff."""
    chunks = [
        RerankedResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            version_id=str(uuid4()),
            project_id=str(uuid4()),
            project_name="Test",
            document_title="Test",
            filename="test.pdf",
            heading_path=None,
            page_number=1,
            chunk_index=i,
            content="Test content",
            metadata={},
            vector_rank=1,
            keyword_rank=1,
            rrf_score=0.5,
            flashrank_score=score,
            original_index=i,
        )
        for i, score in enumerate([0.9, 0.6, 0.4, 0.2])
    ]
    
    # Custom cutoff 0.7
    relevant = await filter_by_relevance(chunks, cutoff=0.7)
    
    # Only first chunk above 0.7
    assert len(relevant) == 1
    assert relevant[0].flashrank_score >= 0.7


@pytest.mark.asyncio
async def test_filter_by_relevance_empty_input():
    """Filter should handle empty input."""
    relevant = await filter_by_relevance([])
    assert relevant == []


@pytest.mark.asyncio
async def test_filter_by_relevance_all_below_threshold():
    """Filter should return empty if all below threshold."""
    chunks = [
        RerankedResult(
            chunk_id=str(uuid4()),
            document_id=str(uuid4()),
            version_id=str(uuid4()),
            project_id=str(uuid4()),
            project_name="Test",
            document_title="Test",
            filename="test.pdf",
            heading_path=None,
            page_number=1,
            chunk_index=0,
            content="Test content",
            metadata={},
            vector_rank=1,
            keyword_rank=1,
            rrf_score=0.5,
            flashrank_score=0.2,
            original_index=0,
        )
    ]
    
    relevant = await filter_by_relevance(chunks, cutoff=0.5)
    assert relevant == []


@pytest.mark.asyncio
async def test_rerank_preserves_original_index(mock_db, mock_embeddings, mock_ranker, mock_search_result):
    """Reranking should preserve original_index for citation numbering."""
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    search_results = [
        mock_search_result(rrf_score=0.8),
        mock_search_result(rrf_score=0.6),
        mock_search_result(rrf_score=0.4),
    ]
    
    with patch.object(retriever.hybrid_retriever, "search", return_value=search_results):
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj1"],
            limit=3,
        )
    
    # Original indices should be 0, 1, 2 (regardless of reranking order)
    original_indices = {r.original_index for r in results}
    assert original_indices == {0, 1, 2}


@pytest.mark.asyncio
async def test_rerank_includes_project_name_in_context(mock_db, mock_embeddings, mock_search_result):
    """Reranking should include project name with content for better ranking."""
    # Create custom ranker that captures rerank requests
    captured_passages = []
    
    def mock_rerank(request):
        captured_passages.extend(request.passages)
        return [
            {**p, "score": 0.9, "meta": p.get("meta", {})}
            for p in request.passages
        ]
    
    mock_ranker = Mock()
    mock_ranker.rerank = mock_rerank
    
    retriever = EnhancedRetriever(mock_db, None, mock_ranker)
    
    search_results = [
        mock_search_result(project_name="ProjectA"),
    ]
    
    with patch.object(retriever.hybrid_retriever, "search", return_value=search_results):
        with patch.object(retriever.hybrid_retriever, "embeddings"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=["proj1"],
                limit=1,
            )
    
    # Check that passage text includes project name
    assert len(captured_passages) == 1
    assert "Project: ProjectA" in captured_passages[0]["text"]


@pytest.mark.asyncio
async def test_round_robin_truncation_ensures_all_projects_represented(
    mock_db, mock_embeddings, mock_ranker, mock_search_result
):
    """Round-robin truncation should include chunks from all 10 projects."""
    from app.core.config import settings
    
    retriever = EnhancedRetriever(mock_db, mock_embeddings, mock_ranker)
    
    # Create 10 projects with 10 chunks each (100 total)
    project_count = 10
    chunks_per_project = 10
    
    def mock_search(query, project_ids, **kwargs):
        project_id = project_ids[0]
        # Return chunks with varying RRF scores
        return [
            mock_search_result(
                project_id=project_id,
                project_name=f"Project{project_id[-1]}",
                rrf_score=0.9 - (i * 0.01),  # Descending scores within project
            )
            for i in range(chunks_per_project)
        ]
    
    project_ids = [f"proj{i}" for i in range(project_count)]
    
    with patch.object(retriever.hybrid_retriever, "search", side_effect=mock_search):
        # Retrieve with max_total=50 (should truncate from 100)
        with patch.object(settings, "RAG_MAX_TOTAL_CANDIDATES", 50):
            results = await retriever.retrieve_and_rerank(
                "test query",
                project_ids=project_ids,
                limit=50,
            )
    
    # Verify all 10 projects are represented
    represented_projects = {r.project_id for r in results}
    assert len(represented_projects) == project_count, (
        f"Expected all {project_count} projects, got {len(represented_projects)}: {represented_projects}"
    )
    
    # Verify we got 50 results (or fewer if reranker returns less)
    assert len(results) <= 50
    
    # Verify distribution is roughly balanced (at least 3 per project with 50 slots / 10 projects)
    project_counts = {pid: sum(1 for r in results if r.project_id == pid) for pid in project_ids}
    for pid, count in project_counts.items():
        assert count >= 3, f"Project {pid} only got {count} chunks (expected at least 3 for balance)"
