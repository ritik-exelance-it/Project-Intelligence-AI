"""Unit tests for enhanced retrieval with multi-project support."""
import pytest
from unittest.mock import Mock, patch, MagicMock
from dataclasses import replace

from app.rag.retrieval import EnhancedRetriever, RerankedResult
from app.rag.retrievers.hybrid import SearchResult
from app.ai.embeddings import EmbeddingError


@pytest.fixture
def mock_db():
    """Mock Supabase client."""
    return Mock()


@pytest.fixture
def mock_embeddings():
    """Mock Ollama embeddings."""
    embeddings = Mock()
    embeddings.embed_batch.return_value = [[0.1] * 384]  # Mock embedding
    return embeddings


@pytest.fixture
def retriever(mock_db, mock_embeddings):
    """Create retriever with mocked dependencies."""
    return EnhancedRetriever(mock_db, mock_embeddings)


@pytest.fixture
def sample_search_results():
    """Create sample search results."""
    return [
        SearchResult(
            chunk_id=f"chunk_{i}",
            document_id=f"doc_{i}",
            version_id=f"ver_{i}",
            project_id=f"proj_{i % 3}",  # 3 projects
            project_name=f"Project {i % 3}",
            document_title=f"Document {i}",
            filename=f"file_{i}.pdf",
            heading_path=f"Section {i}",
            page_number=i,
            chunk_index=i,
            content=f"Content chunk {i}",
            metadata={},
            vector_rank=i,
            keyword_rank=i,
            rrf_score=1.0 / (i + 1),
            rerank_score=None,  # No reranking yet
        )
        for i in range(10)
    ]


# Test 1: Never rerank twice - retrieval gets unreranked results, then reranks once
@pytest.mark.asyncio
async def test_rerank_once_only(retriever, sample_search_results):
    """Verify reranking happens exactly once after merging all results."""
    # Patch rerank in BOTH modules and count total calls
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.rerank_results') as mock_rerank_retrieval, patch(
        'app.rag.rerank.rerank'
    ) as mock_rerank_hybrid, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = True
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        mock_settings.RERANK_RELEVANCE_CUTOFF = 0.5
        
        # Mock rerank to return same results with rerank_score added
        def add_rerank_score(query, results):
            return [
                replace(r, rerank_score=0.8 - i * 0.05) 
                for i, r in enumerate(results)
            ]
        
        mock_rerank_retrieval.return_value = add_rerank_score("test", sample_search_results)
        mock_rerank_hybrid.return_value = add_rerank_score("test", sample_search_results)
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=5,
        )
        
        # Verify rerank called exactly once TOTAL across both modules
        total_calls = mock_rerank_retrieval.call_count + mock_rerank_hybrid.call_count
        assert total_calls == 1, f"Expected 1 rerank call total, got {total_calls}"
        
        # It should be in retrieval.py (not hybrid.py since we pass rerank=False)
        assert mock_rerank_retrieval.call_count == 1
        assert mock_rerank_hybrid.call_count == 0


# Test 2: Embed query once and pass to all project searches
@pytest.mark.asyncio
async def test_embed_query_once_for_multiple_projects(retriever):
    """Verify query is embedded once for multi-project searches."""
    # Create fake embeddings that tracks calls
    embed_call_count = 0
    
    def fake_embed(texts):
        nonlocal embed_call_count
        embed_call_count += 1
        return [[0.1] * 384 for _ in texts]
    
    retriever.hybrid_retriever.embeddings.embed_batch = fake_embed
    
    mock_results = [
        SearchResult(
            chunk_id=f"chunk_{i}",
            document_id=f"doc_{i}",
            version_id="v1",
            project_id=f"proj_{i}",
            project_name=f"Project {i}",
            document_title="Doc",
            filename="file.pdf",
            heading_path=None,
            page_number=1,
            chunk_index=0,
            content="content",
            metadata={},
            vector_rank=1,
            keyword_rank=1,
            rrf_score=0.9,
            rerank_score=None,
        )
        for i in range(3)
    ]
    
    # Mock the RPC call to return results
    mock_response = Mock()
    mock_response.data = [
        {
            "chunk_id": r.chunk_id,
            "document_id": r.document_id,
            "version_id": r.version_id,
            "project_id": r.project_id,
            "project_name": r.project_name,
            "document_title": r.document_title,
            "filename": r.filename,
            "heading_path": r.heading_path,
            "page_number": r.page_number,
            "chunk_index": r.chunk_index,
            "content": r.content,
            "metadata": r.metadata,
            "vector_rank": r.vector_rank,
            "keyword_rank": r.keyword_rank,
            "rrf_score": r.rrf_score,
        }
        for r in [mock_results[i % 3] for i in range(3)]
    ]
    
    mock_rpc = Mock(return_value=mock_response)
    mock_rpc.execute = Mock(return_value=mock_response)
    retriever.hybrid_retriever.db.rpc = Mock(return_value=mock_rpc)
    
    with patch('app.rag.retrieval.rerank_results'), patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        
        await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0", "proj_1", "proj_2"],
            limit=5,
        )
        
        # Verify embed_batch called exactly once
        assert embed_call_count == 1


# Test 3: Apply cutoff only to rerank_score
@pytest.mark.asyncio
async def test_cutoff_with_reranking_enabled(retriever, sample_search_results):
    """Verify cutoff uses rerank_score when reranking is enabled."""
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.rerank_results') as mock_rerank, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = True
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        
        # Mock rerank with varying scores
        def add_rerank_score(query, results):
            return [
                replace(r, rerank_score=0.8 if i < 3 else 0.3)
                for i, r in enumerate(results)
            ]
        
        mock_rerank.return_value = add_rerank_score("test", sample_search_results)
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=10,
            relevance_cutoff=0.5,
        )
        
        # Only first 3 should pass (rerank_score >= 0.5)
        assert len(results) == 3
        assert all(r.rerank_score >= 0.5 for r in results)


@pytest.mark.asyncio
async def test_cutoff_not_applied_when_reranking_disabled(retriever, sample_search_results):
    """Verify cutoff NOT applied when reranking is disabled - keeps all results."""
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.settings') as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        
        # Sample results have rrf_score = 1.0/(i+1)
        # First has 1.0, second 0.5, third 0.33, etc.
        # With cutoff 0.5, if applied to rrf would filter, but it shouldn't
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=10,
            relevance_cutoff=0.5,
        )
        
        # All 10 results kept (no filtering on rrf_score)
        assert len(results) == 10
        assert all(r.rerank_score is None for r in results)


@pytest.mark.asyncio
async def test_no_cutoff_on_low_rrf_scores(retriever):
    """Verify realistic low RRF scores (0.016) are NOT filtered out."""
    # Create results with realistic low RRF scores
    low_rrf_results = [
        SearchResult(
            chunk_id=f"chunk_{i}",
            document_id=f"doc_{i}",
            version_id="v1",
            project_id="proj_0",
            project_name="Project 0",
            document_title="Doc",
            filename="file.pdf",
            heading_path=None,
            page_number=1,
            chunk_index=i,
            content=f"content {i}",
            metadata={},
            vector_rank=i,
            keyword_rank=i,
            rrf_score=0.016,  # Realistic low RRF score
            rerank_score=None,
        )
        for i in range(5)
    ]
    
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=low_rrf_results
    ), patch('app.rag.retrieval.settings') as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=10,
            relevance_cutoff=0.5,  # High cutoff but should not apply to rrf_score
        )
        
        # All 5 results kept despite low rrf_score
        assert len(results) == 5
        assert all(r.rrf_score == 0.016 for r in results)


@pytest.mark.asyncio
async def test_cutoff_not_applied_when_reranking_unavailable(retriever, sample_search_results):
    """Verify cutoff not applied when reranker fails (returns None scores)."""
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.rerank_results') as mock_rerank, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = True
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        
        # Mock rerank failure - returns results with rerank_score=None
        mock_rerank.return_value = sample_search_results
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=10,
            relevance_cutoff=0.5,
        )
        
        # All results kept when rerank fails
        assert len(results) == 10
        assert all(r.rerank_score is None for r in results)


# Test 4: Raise error when project loading fails
@pytest.mark.asyncio
async def test_error_when_project_loading_fails(retriever):
    """Verify error raised when loading active projects fails."""
    with patch.object(
        retriever.db.table('projects'), 'select'
    ) as mock_select:
        mock_select.side_effect = Exception("Database connection failed")
        
        with pytest.raises(ValueError, match="Failed to load active projects"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=None,  # Triggers project loading
                limit=5,
            )


# Test 5: Zero matches returns empty list
@pytest.mark.asyncio
async def test_zero_matches_returns_empty_list(retriever):
    """Verify zero matches returns [] without raising."""
    # Mock RPC to return empty results
    mock_response = Mock()
    mock_response.data = []
    mock_rpc = Mock(return_value=mock_response)
    mock_rpc.execute = Mock(return_value=mock_response)
    retriever.hybrid_retriever.db.rpc = Mock(return_value=mock_rpc)
    
    with patch('app.rag.retrieval.settings') as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RERANK_RELEVANCE_CUTOFF = 0.5
        
        results = await retriever.retrieve_and_rerank(
            "nonexistent query",
            project_ids=["proj_0"],
            limit=5,
        )
        
        assert results == []


# Test 6: No active projects returns empty list
@pytest.mark.asyncio
async def test_no_active_projects_returns_empty(retriever):
    """Verify no active projects returns [] without raising."""
    # Mock database query to return empty active projects
    mock_execute_result = Mock()
    mock_execute_result.data = []
    
    mock_eq = Mock()
    mock_eq.execute = Mock(return_value=mock_execute_result)
    
    mock_select = Mock()
    mock_select.eq = Mock(return_value=mock_eq)
    
    mock_table = Mock()
    mock_table.select = Mock(return_value=mock_select)
    
    retriever.db.table = Mock(return_value=mock_table)
    
    results = await retriever.retrieve_and_rerank(
        "test query",
        project_ids=None,  # Should load active projects
        limit=5,
    )
    
    assert results == []


# Test 7: Raise error when all searches fail
@pytest.mark.asyncio
async def test_error_when_project_loading_fails(retriever):
    """Verify error raised when loading active projects fails."""
    with patch.object(
        retriever.db.table('projects'), 'select'
    ) as mock_select:
        mock_select.side_effect = Exception("Database connection failed")
        
        with pytest.raises(ValueError, match="Failed to load active projects"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=None,  # Triggers project loading
                limit=5,
            )


# Test 7: Raise error when all searches fail
@pytest.mark.asyncio
async def test_error_when_all_searches_fail(retriever):
    """Verify error raised when all project searches fail."""
    with patch.object(
        retriever.hybrid_retriever, 'search'
    ) as mock_search:
        mock_search.side_effect = Exception("Search failed")
        
        with pytest.raises(ValueError, match="Search failed for project proj_0"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=["proj_0"],
                limit=5,
            )


@pytest.mark.asyncio
async def test_error_when_all_multi_project_searches_fail(retriever):
    """Verify error raised when all searches in multi-project mode fail."""
    with patch.object(
        retriever.hybrid_retriever, 'search'
    ) as mock_search, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        
        mock_search.side_effect = Exception("Search failed")
        
        with pytest.raises(ValueError, match="All 3 project searches failed"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=["proj_0", "proj_1", "proj_2"],
                limit=5,
            )


# Test 8: project_ids=None vs []
@pytest.mark.asyncio
async def test_project_ids_none_loads_active_projects(retriever, sample_search_results):
    """Verify project_ids=None loads all active projects."""
    # Mock database query chain properly
    mock_execute_result = Mock()
    mock_execute_result.data = [{"id": "proj_0"}, {"id": "proj_1"}]
    
    mock_eq = Mock()
    mock_eq.execute = Mock(return_value=mock_execute_result)
    
    mock_select = Mock()
    mock_select.eq = Mock(return_value=mock_eq)
    
    mock_table = Mock()
    mock_table.select = Mock(return_value=mock_select)
    
    retriever.db.table = Mock(return_value=mock_table)
    
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.settings') as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=None,  # Should load active projects
            limit=5,
        )
        
        # Verify projects table was queried
        retriever.db.table.assert_called_with("projects")
        mock_table.select.assert_called_with("id")
        mock_select.eq.assert_called_with("status", "active")
        assert len(results) > 0


@pytest.mark.asyncio
async def test_project_ids_empty_list_returns_empty(retriever):
    """Verify project_ids=[] returns empty list immediately."""
    results = await retriever.retrieve_and_rerank(
        "test query",
        project_ids=[],  # Empty list = no projects
        limit=5,
    )
    
    assert results == []


# Test 7: Round-robin interleaving ensures all projects in top 5
@pytest.mark.asyncio
async def test_round_robin_top_5_has_all_projects(retriever):
    """Verify round-robin interleaving ensures top 5 aren't all from one project."""
    # Create fake RPC data for 3 projects with 5 chunks each
    fake_rpc_data = []
    for proj_idx in range(3):
        for chunk_idx in range(5):
            fake_rpc_data.append({
                "chunk_id": f"chunk_{proj_idx}_{chunk_idx}",
                "document_id": f"doc_{proj_idx}",
                "version_id": "v1",
                "project_id": f"proj_{proj_idx}",
                "project_name": f"Project {proj_idx}",
                "document_title": "Doc",
                "filename": "file.pdf",
                "heading_path": None,
                "page_number": 1,
                "chunk_index": chunk_idx,
                "content": f"content {proj_idx} {chunk_idx}",
                "metadata": {},
                "vector_rank": chunk_idx,
                "keyword_rank": chunk_idx,
                # Give project 0 highest scores so without interleaving it would dominate
                "rrf_score": 0.9 - proj_idx * 0.2 - chunk_idx * 0.01,
            })
    
    # Mock RPC to return this data
    mock_response = Mock()
    mock_response.data = fake_rpc_data
    mock_rpc = Mock(return_value=mock_response)
    mock_rpc.execute = Mock(return_value=mock_response)
    retriever.hybrid_retriever.db.rpc = Mock(return_value=mock_rpc)
    
    with patch('app.rag.retrieval.rerank_results') as mock_rerank, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_CHUNKS_PER_PROJECT = 5
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        mock_settings.RERANK_RELEVANCE_CUTOFF = 0.5
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0", "proj_1", "proj_2"],
            limit=5,
        )
        
        # Verify all 3 projects appear in top 5
        top_5_projects = {r.project_id for r in results[:5]}
        assert len(top_5_projects) == 3, f"Expected all 3 projects in top 5, got {top_5_projects}"
        assert "proj_0" in top_5_projects
        assert "proj_1" in top_5_projects
        assert "proj_2" in top_5_projects


# Test 8: Round-robin truncation with balanced representation
@pytest.mark.asyncio
async def test_round_robin_truncation_balanced(retriever):
    """Verify round-robin truncation represents all projects."""
    # Create 100 candidates from 10 projects (10 each)
    candidates = []
    for proj_idx in range(10):
        for chunk_idx in range(10):
            candidates.append(
                SearchResult(
                    chunk_id=f"chunk_{proj_idx}_{chunk_idx}",
                    document_id=f"doc_{proj_idx}",
                    version_id="v1",
                    project_id=f"proj_{proj_idx}",
                    project_name=f"Project {proj_idx}",
                    document_title="Doc",
                    filename="file.pdf",
                    heading_path=None,
                    page_number=1,
                    chunk_index=chunk_idx,
                    content="content",
                    metadata={},
                    vector_rank=1,
                    keyword_rank=1,
                    rrf_score=0.9 - chunk_idx * 0.01,  # Decreasing per project
                    rerank_score=None,
                )
            )
    
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=candidates
    ), patch('app.rag.retrieval.settings') as mock_settings:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_CHUNKS_PER_PROJECT = 10
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50  # Triggers truncation
        mock_settings.RAG_PROJECT_CONCURRENCY = 3
        
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=[f"proj_{i}" for i in range(10)],
            limit=50,
        )
        
        # Verify all 10 projects represented
        unique_projects = {r.project_id for r in results}
        assert len(unique_projects) == 10, "All 10 projects must be represented"
        
        # Verify truncation happened
        assert len(results) <= 50


# Test 8: Score logging without document content
@pytest.mark.asyncio
async def test_score_logging_no_content(retriever, sample_search_results):
    """Verify score logging contains no query or document text."""
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.settings') as mock_settings, patch(
        'app.rag.retrieval.logger'
    ) as mock_logger:
        mock_settings.RERANK_ENABLED = False
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        
        await retriever.retrieve_and_rerank(
            "sensitive query text",
            project_ids=["proj_0"],
            limit=5,
        )
        
        # Find the score logging call
        log_calls = [
            call for call in mock_logger.info.call_args_list
            if call[0][0] == "retrieval_scores_logged"
        ]
        
        assert len(log_calls) > 0, "Score logging call should exist"
        
        # Check the logged data doesn't contain query text or content
        log_call = log_calls[0]
        log_kwargs = log_call[1]  # keyword arguments
        
        # Verify no query text (only query_length)
        assert "sensitive query text" not in str(log_kwargs)
        # Verify no document content
        assert "Content chunk" not in str(log_kwargs)
        # Verify query_length is logged
        assert "query_length" in log_kwargs
        assert log_kwargs["query_length"] == len("sensitive query text")


# Test 9: Embedding error propagation
@pytest.mark.asyncio
async def test_embedding_error_propagates(retriever):
    """Verify EmbeddingError is propagated from query embedding."""
    with patch.object(
        retriever.hybrid_retriever.embeddings, 'embed_batch'
    ) as mock_embed:
        mock_embed.side_effect = EmbeddingError("Embedding service unavailable")
        
        with pytest.raises(EmbeddingError, match="Embedding service unavailable"):
            await retriever.retrieve_and_rerank(
                "test query",
                project_ids=["proj_0"],
                limit=5,
            )


# Test 10: Close cleans up resources
def test_close_cleans_up(retriever):
    """Verify close() cleans up hybrid retriever."""
    with patch.object(retriever.hybrid_retriever, 'close') as mock_close:
        retriever.close()
        mock_close.assert_called_once()


# Test 11: RerankedResult conversion
def test_reranked_result_from_search_result():
    """Verify RerankedResult correctly converts from SearchResult."""
    search_result = SearchResult(
        chunk_id="chunk_1",
        document_id="doc_1",
        version_id="v1",
        project_id="proj_1",
        project_name="Test Project",
        document_title="Test Doc",
        filename="test.pdf",
        heading_path="Section 1",
        page_number=1,
        chunk_index=0,
        content="Test content",
        metadata={"key": "value"},
        vector_rank=1,
        keyword_rank=2,
        rrf_score=0.95,
        rerank_score=0.88,
    )
    
    reranked = RerankedResult.from_search_result(search_result, original_index=5)
    
    assert reranked.chunk_id == "chunk_1"
    assert reranked.rerank_score == 0.88
    assert reranked.rrf_score == 0.95
    assert reranked.original_index == 5


# Test 12: Default cutoff is applied when relevance_cutoff=None
@pytest.mark.asyncio
async def test_default_cutoff_applied(retriever, sample_search_results):
    """Verify settings.RERANK_RELEVANCE_CUTOFF is used when relevance_cutoff=None."""
    with patch.object(
        retriever.hybrid_retriever, 'search', return_value=sample_search_results
    ), patch('app.rag.retrieval.rerank_results') as mock_rerank, patch(
        'app.rag.retrieval.settings'
    ) as mock_settings:
        mock_settings.RERANK_ENABLED = True
        mock_settings.RAG_MAX_TOTAL_CANDIDATES = 50
        mock_settings.RERANK_RELEVANCE_CUTOFF = 0.6  # Default cutoff
        
        # Mock rerank with varying scores
        def add_rerank_score(query, results):
            return [
                replace(r, rerank_score=0.8 if i < 2 else 0.4)
                for i, r in enumerate(results)
            ]
        
        mock_rerank.return_value = add_rerank_score("test", sample_search_results)
        
        # Don't pass relevance_cutoff - should use default 0.6
        results = await retriever.retrieve_and_rerank(
            "test query",
            project_ids=["proj_0"],
            limit=10,
            # relevance_cutoff=None (default)
        )
        
        # Only first 2 should pass (rerank_score >= 0.6)
        assert len(results) == 2
        assert all(r.rerank_score >= 0.6 for r in results)
