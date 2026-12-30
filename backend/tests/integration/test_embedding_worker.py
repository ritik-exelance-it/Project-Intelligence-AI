"""Integration tests for embedding worker (mocked Ollama and DB)."""
import pytest
from unittest.mock import Mock, AsyncMock, MagicMock, patch
from app.services.embedding_service import EmbeddingService
from app.ingestion.parser import parse_document
from app.ingestion.chunker import chunk_blocks


@pytest.mark.asyncio
async def test_full_embedding_pipeline_with_mocks(mock_ollama_embeddings, tmp_path):
    """Test complete pipeline from document to chunks with mocked dependencies."""
    # Create a simple test PDF content
    test_content = b"%PDF-1.4\nTest content"
    
    # Mock database
    mock_db = Mock()
    
    # Mock get_job - returns job data
    job_response = Mock()
    job_response.data = [{
        "id": "job-123",
        "document_version_id": "version-123",
        "status": "running",
    }]
    
    # Mock get_document_version
    version_response = Mock()
    version_response.data = [{
        "id": "version-123",
        "document_id": "doc-123",
        "original_filename": "test.txt",
        "storage_path": "test/test.txt",
        "status": "approved_pending_index",
    }]
    
    # Mock get_project_id
    project_response = Mock()
    project_response.data = [{"project_id": "project-123"}]
    
    # Set up mock chain for different calls
    select_mock = Mock()
    eq_mock = Mock()
    execute_mock = Mock()
    
    execute_mock.side_effect = [job_response, version_response, project_response]
    eq_mock.return_value.execute = execute_mock
    select_mock.return_value.eq = eq_mock
    mock_db.table.return_value.select = select_mock
    
    # Mock update for heartbeat
    update_mock = Mock()
    update_mock.return_value.eq.return_value.execute.return_value = Mock()
    mock_db.table.return_value.update = update_mock
    
    # Mock storage fetch
    mock_db.storage.from_.return_value.download.return_value = b"This is test content for embedding."
    
    # Mock RPC call for mark_indexed
    mock_db.rpc.return_value.execute.return_value = Mock(data=[True])
    
    # Create service
    service = EmbeddingService(mock_db, "test-worker")
    
    # Process job (will use mocked Ollama from fixture)
    with patch('app.services.embedding_service.parse_document') as mock_parse:
        from app.ingestion.chunker import Block
        
        # Mock parse to return simple blocks
        mock_parsed = Mock()
        mock_parsed.blocks = [
            Block(kind="paragraph", text="This is test content.", page=1),
        ]
        
        with patch('app.services.embedding_service.run_isolated', return_value=mock_parsed):
            await service.process_embedding_job("job-123")
    
    # Verify RPC was called to mark indexed
    assert mock_db.rpc.called
    call_args = mock_db.rpc.call_args
    assert call_args[0][0] == "replace_chunks_and_mark_indexed"
    
    await service.close()


@pytest.mark.asyncio  
async def test_embedding_service_handles_parse_error(mock_ollama_embeddings):
    """Test that service handles parsing errors gracefully."""
    from app.ingestion.extractors import DocumentParseError
    
    mock_db = Mock()
    
    # Mock get_job
    job_response = Mock()
    job_response.data = [{
        "id": "job-123",
        "document_version_id": "version-123",
        "status": "running",
    }]
    
    version_response = Mock()
    version_response.data = [{
        "id": "version-123",
        "document_id": "doc-123",
        "original_filename": "test.pdf",
        "storage_path": "test/test.pdf",
    }]
    
    project_response = Mock()
    project_response.data = [{"project_id": "project-123"}]
    
    select_mock = Mock()
    eq_mock = Mock()
    execute_mock = Mock()
    
    execute_mock.side_effect = [job_response, version_response, project_response]
    eq_mock.return_value.execute = execute_mock
    select_mock.return_value.eq = eq_mock
    mock_db.table.return_value.select = select_mock
    
    # Mock update for heartbeat
    update_mock = Mock()
    update_mock.return_value.eq.return_value.execute.return_value = Mock()
    mock_db.table.return_value.update = update_mock
    
    mock_db.storage.from_.return_value.download.return_value = b"invalid content"
    mock_db.rpc.return_value.execute.return_value = Mock(data=[True])
    
    service = EmbeddingService(mock_db, "test-worker")
    
    # Mock parse to raise error
    with patch('app.services.embedding_service.run_isolated', side_effect=DocumentParseError("Parse failed")):
        with pytest.raises(Exception):
            await service.process_embedding_job("job-123")
    
    # Verify mark_failed was called
    assert mock_db.rpc.called
    call_args = mock_db.rpc.call_args
    assert call_args[0][0] == "mark_embedding_job_failed"
    
    await service.close()


@pytest.mark.asyncio
async def test_embedding_service_updates_heartbeat(mock_ollama_embeddings):
    """Test that service updates heartbeat during long jobs."""
    mock_db = Mock()
    
    # Track heartbeat updates
    heartbeat_calls = []
    
    def track_heartbeat(*args, **kwargs):
        heartbeat_calls.append(args)
        return Mock(data=[])
    
    mock_db.table.return_value.update.return_value.eq.return_value.execute.side_effect = track_heartbeat
    
    service = EmbeddingService(mock_db, "test-worker")
    
    # Update heartbeat
    await service._update_heartbeat("job-123")
    
    # Should have been called
    assert len(heartbeat_calls) > 0
    
    await service.close()


@pytest.mark.asyncio
async def test_empty_document_handled_gracefully(mock_ollama_embeddings):
    """Test that documents with no content are handled without errors."""
    mock_db = Mock()
    
    # Mock get_job
    job_response = Mock()
    job_response.data = [{
        "id": "job-123",
        "document_version_id": "version-123",
        "status": "running",
    }]
    
    version_response = Mock()
    version_response.data = [{
        "id": "version-123",
        "document_id": "doc-123",
        "original_filename": "empty.txt",
        "storage_path": "test/empty.txt",
    }]
    
    project_response = Mock()
    project_response.data = [{"project_id": "project-123"}]
    
    select_mock = Mock()
    eq_mock = Mock()
    execute_mock = Mock()
    
    execute_mock.side_effect = [job_response, version_response, project_response]
    eq_mock.return_value.execute = execute_mock
    select_mock.return_value.eq = eq_mock
    mock_db.table.return_value.select = select_mock
    
    # Mock update for heartbeat
    update_mock = Mock()
    update_mock.return_value.eq.return_value.execute.return_value = Mock()
    mock_db.table.return_value.update = update_mock
    
    mock_db.storage.from_.return_value.download.return_value = b""
    mock_db.rpc.return_value.execute.return_value = Mock(data=[True])
    
    service = EmbeddingService(mock_db, "test-worker")
    
    # Mock parse to return no blocks
    with patch('app.services.embedding_service.run_isolated') as mock_isolated:
        mock_parsed = Mock()
        mock_parsed.blocks = []
        mock_isolated.return_value = mock_parsed
        
        # Should complete without error
        await service.process_embedding_job("job-123")
    
    # Should still mark as indexed (with 0 chunks)
    assert mock_db.rpc.called
    
    await service.close()


def test_text_file_parsing_works():
    """Test that text files can be parsed successfully."""
    content = b"This is a simple text file.\nWith multiple lines.\n"
    
    parsed = parse_document("test.txt", content)
    
    assert parsed is not None
    assert len(parsed.blocks) > 0
    assert any("simple text file" in block.text for block in parsed.blocks)


def test_markdown_file_parsing_works():
    """Test that markdown files can be parsed successfully."""
    content = b"# Heading\n\nThis is a paragraph.\n\n## Subheading\n\nMore content."
    
    parsed = parse_document("test.md", content)
    
    assert parsed is not None
    assert len(parsed.blocks) > 0
    
    # Should have heading blocks
    headings = [b for b in parsed.blocks if b.kind == "heading"]
    assert len(headings) > 0
