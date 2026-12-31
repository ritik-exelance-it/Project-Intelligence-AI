"""Unit tests for hybrid retriever."""
from __future__ import annotations

from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.ai.embeddings import EmbeddingError
from app.rag.retrievers.hybrid import HybridRetriever, SearchResult


@pytest.fixture
def mock_embeddings():
    """Mock OllamaEmbeddings."""
    embeddings = Mock()
    embeddings.embed_batch.return_value = [[0.1] * 768]
    embeddings.client = Mock()
    embeddings.client.timeout = 15.0
    return embeddings


@pytest.fixture
def mock_db():
    """Mock Supabase client."""
    db = Mock()
    return db


def test_search_prepends_query_prefix(mock_db, mock_embeddings):
    """Search should prepend 'search_query: ' to the query before embedding."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.search("test query")
    
    # Verify prefix was added
    mock_embeddings.embed_batch.assert_called_once_with(["search_query: test query"])


def test_search_calls_hybrid_search_rpc(mock_db, mock_embeddings):
    """Search should call hybrid_search_chunks RPC with correct parameters."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.search("test query", limit=5, candidate_count=20)
    
    # Verify RPC call
    mock_db.rpc.assert_called_once_with(
        "hybrid_search_chunks",
        {
            "p_query_text": "test query",
            "p_query_embedding": [0.1] * 768,
            "p_match_count": 5,
            "p_candidate_count": 20,
            "p_project_ids": None,
            "p_document_ids": None,
        },
    )


def test_search_with_project_filter(mock_db, mock_embeddings):
    """Search should pass project IDs as strings."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    project_id = uuid4()
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.search("test", project_ids=[project_id])
    
    # Verify project_ids were passed correctly
    mock_db.rpc.assert_called_once()
    args, kwargs = mock_db.rpc.call_args
    # Function name is first positional arg, params are second
    assert args[0] == "hybrid_search_chunks"
    assert args[1]["p_project_ids"] == [str(project_id)]


def test_search_with_document_filter(mock_db, mock_embeddings):
    """Search should pass document IDs as strings."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    doc_id = uuid4()
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.search("test", document_ids=[doc_id])
    
    # Verify document_ids were passed correctly
    mock_db.rpc.assert_called_once()
    args, kwargs = mock_db.rpc.call_args
    assert args[0] == "hybrid_search_chunks"
    assert args[1]["p_document_ids"] == [str(doc_id)]


def test_search_preserves_empty_filters(mock_db, mock_embeddings):
    """Empty filter lists should remain empty instead of becoming NULL."""
    mock_db.rpc.return_value.execute.return_value.data = []

    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.search("test", project_ids=[], document_ids=[])

    args, _ = mock_db.rpc.call_args
    assert args[1]["p_project_ids"] == []
    assert args[1]["p_document_ids"] == []


def test_search_returns_typed_results(mock_db, mock_embeddings):
    """Search should parse RPC response into SearchResult objects."""
    chunk_id = str(uuid4())
    doc_id = str(uuid4())
    version_id = str(uuid4())
    project_id = str(uuid4())
    
    mock_db.rpc.return_value.execute.return_value.data = [
        {
            "chunk_id": chunk_id,
            "document_id": doc_id,
            "version_id": version_id,
            "project_id": project_id,
            "project_name": "Test Project",
            "document_title": "Test Doc",
            "filename": "test.pdf",
            "heading_path": "Chapter 1 > Section A",
            "page_number": 5,
            "chunk_index": 2,
            "content": "Test content",
            "metadata": {"key": "value"},
            "vector_rank": 1,
            "keyword_rank": 3,
            "rrf_score": 0.042,
        }
    ]
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    results = retriever.search("test query")
    
    assert len(results) == 1
    result = results[0]
    assert isinstance(result, SearchResult)
    assert result.chunk_id == chunk_id
    assert result.document_id == doc_id
    assert result.version_id == version_id
    assert result.project_id == project_id
    assert result.project_name == "Test Project"
    assert result.document_title == "Test Doc"
    assert result.filename == "test.pdf"
    assert result.heading_path == "Chapter 1 > Section A"
    assert result.page_number == 5
    assert result.chunk_index == 2
    assert result.content == "Test content"
    assert result.metadata == {"key": "value"}
    assert result.vector_rank == 1
    assert result.keyword_rank == 3
    assert result.rrf_score == 0.042


def test_search_handles_null_ranks(mock_db, mock_embeddings):
    """Search should handle null ranks (keyword-only or vector-only hits)."""
    mock_db.rpc.return_value.execute.return_value.data = [
        {
            "chunk_id": str(uuid4()),
            "document_id": str(uuid4()),
            "version_id": str(uuid4()),
            "project_id": str(uuid4()),
            "project_name": "Test",
            "document_title": "Test",
            "filename": "test.pdf",
            "heading_path": None,
            "page_number": None,
            "chunk_index": 0,
            "content": "Test",
            "metadata": {},
            "vector_rank": None,  # Keyword-only hit
            "keyword_rank": 1,
            "rrf_score": 0.016,
        }
    ]
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    results = retriever.search("test")
    
    assert len(results) == 1
    assert results[0].vector_rank is None
    assert results[0].keyword_rank == 1


def test_search_propagates_embedding_error(mock_db, mock_embeddings):
    """Search should propagate EmbeddingError when embedding fails."""
    mock_embeddings.embed_batch.side_effect = EmbeddingError("Ollama down")
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    
    with pytest.raises(EmbeddingError, match="Ollama down"):
        retriever.search("test query")


def test_search_sets_timeout(mock_db, mock_embeddings):
    """Retriever should set embedding timeout for search."""
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings, timeout=15.0)
    
    assert retriever.timeout == 15.0
    assert mock_embeddings.client.timeout == 15.0


def test_close_does_not_close_injected_embeddings(mock_db, mock_embeddings):
    """Injected shared embeddings should remain open."""
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    retriever.close()
    mock_embeddings.close.assert_not_called()


def test_search_with_empty_results(mock_db, mock_embeddings):
    """Search should handle empty result sets."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    results = retriever.search("nonexistent query")
    
    assert results == []


def test_search_with_precomputed_embedding_skips_embed(mock_db, mock_embeddings):
    """Search with query_embedding parameter should not call embed_batch."""
    mock_db.rpc.return_value.execute.return_value.data = []
    
    retriever = HybridRetriever(mock_db, embeddings=mock_embeddings)
    precomputed_embedding = [0.1] * 384
    
    retriever.search("test query", query_embedding=precomputed_embedding)
    
    # embed_batch should NOT be called when embedding is provided
    mock_embeddings.embed_batch.assert_not_called()
    
    # Verify RPC was called with the provided embedding
    mock_db.rpc.assert_called_once()
    call_kwargs = mock_db.rpc.call_args[0][1]  # Second positional arg is the params dict
    assert call_kwargs["p_query_embedding"] == precomputed_embedding

