"""Unit tests for embedding service with mocked Ollama."""
import pytest
from unittest.mock import Mock, AsyncMock, MagicMock
from app.services.embedding_service import EmbeddingService
from app.ingestion.chunker import Block, chunk_blocks


@pytest.mark.asyncio
async def test_embeddings_have_correct_dimension(mock_ollama_embeddings):
    """Test that embeddings have exactly 768 dimensions."""
    from app.ai.embeddings import OllamaEmbeddings
    
    embeddings = OllamaEmbeddings()
    result = await embeddings.embed_text("test text")
    
    assert len(result) == 768
    assert all(isinstance(v, (int, float)) for v in result)


@pytest.mark.asyncio
async def test_embedding_validation_accepts_valid():
    """Test that valid embeddings pass validation."""
    from app.ai.embeddings import OllamaEmbeddings
    
    embeddings = OllamaEmbeddings()
    valid_embedding = [0.1] * 768
    
    # Should not raise
    embeddings.validate_embedding(valid_embedding)


@pytest.mark.asyncio
async def test_embedding_validation_rejects_wrong_dimension():
    """Test that embeddings with wrong dimensions are rejected."""
    from app.ai.embeddings import OllamaEmbeddings, InvalidEmbeddingError
    
    embeddings = OllamaEmbeddings()
    wrong_dim = [0.1] * 512  # Wrong dimension
    
    with pytest.raises(InvalidEmbeddingError, match="dimension mismatch"):
        embeddings.validate_embedding(wrong_dim)


@pytest.mark.asyncio
async def test_embedding_validation_rejects_nan():
    """Test that embeddings with NaN are rejected."""
    from app.ai.embeddings import OllamaEmbeddings, InvalidEmbeddingError
    import math
    
    embeddings = OllamaEmbeddings()
    with_nan = [0.1] * 767 + [math.nan]
    
    with pytest.raises(InvalidEmbeddingError, match="NaN"):
        embeddings.validate_embedding(with_nan)


@pytest.mark.asyncio
async def test_embedding_validation_rejects_infinity():
    """Test that embeddings with infinity are rejected."""
    from app.ai.embeddings import OllamaEmbeddings, InvalidEmbeddingError
    import math
    
    embeddings = OllamaEmbeddings()
    with_inf = [0.1] * 767 + [math.inf]
    
    with pytest.raises(InvalidEmbeddingError, match="infinity"):
        embeddings.validate_embedding(with_inf)


def test_chunker_preserves_structure(sample_pdf_blocks):
    """Test that chunker respects document structure."""
    chunks = chunk_blocks(sample_pdf_blocks)
    
    # Should create chunks
    assert len(chunks) > 0
    
    # First chunk should include heading
    assert "Introduction" in chunks[0].content or "Introduction" in chunks[0].heading_path
    
    # Chunks should have page numbers
    assert any(chunk.page_number is not None for chunk in chunks)
    
    # Chunks should have sequential indices
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_index == i


def test_chunker_handles_tables(sample_pdf_blocks):
    """Test that chunker doesn't split tables inappropriately."""
    chunks = chunk_blocks(sample_pdf_blocks)
    
    # Find chunk containing table
    table_chunk = next((c for c in chunks if "Column1" in c.content), None)
    assert table_chunk is not None
    
    # Table should be intact (has header and separator)
    assert "Column1" in table_chunk.content
    assert "Column2" in table_chunk.content


def test_embedding_text_adds_context():
    """Test that embedding_text() adds metadata context."""
    from app.ingestion.chunker import Chunk, embedding_text
    
    chunk = Chunk(
        chunk_index=0,
        content="This is the main content of the chunk.",
        heading_path="Introduction > Overview",
        page_number=5,
        metadata={},
    )
    
    result = embedding_text(chunk)
    
    # Should include prefix
    assert result.startswith("search_document:")
    
    # Should include heading path
    assert "Introduction > Overview" in result
    
    # Should include content
    assert "This is the main content" in result


def test_no_duplicate_chunks_on_rerun():
    """Test idempotency - processing same blocks returns same chunks."""
    from app.ingestion.chunker import Block
    
    blocks = [
        Block(kind="heading", text="Test", level=1, page=1),
        Block(kind="paragraph", text="Content", page=1),
    ]
    
    # Process twice
    chunks1 = chunk_blocks(blocks)
    chunks2 = chunk_blocks(blocks)
    
    # Should produce identical results
    assert len(chunks1) == len(chunks2)
    for c1, c2 in zip(chunks1, chunks2):
        assert c1.content == c2.content
        assert c1.chunk_index == c2.chunk_index
        assert c1.heading_path == c2.heading_path


@pytest.mark.asyncio
async def test_batch_embedding(mock_ollama_embeddings):
    """Test that batch embedding works correctly."""
    from app.ai.embeddings import OllamaEmbeddings
    
    embeddings = OllamaEmbeddings()
    texts = ["text1", "text2", "text3"]
    
    results = await embeddings.embed_batch(texts)
    
    assert len(results) == 3
    assert all(len(emb) == 768 for emb in results)


@pytest.mark.asyncio
async def test_embedding_service_generates_embeddings_for_chunks(mock_ollama_embeddings, sample_pdf_blocks):
    """Test that embedding service can generate embeddings for chunks."""
    from app.services.embedding_service import EmbeddingService
    
    # Mock database
    mock_db = Mock()
    worker_id = "test-worker"
    
    service = EmbeddingService(mock_db, worker_id)
    
    # Generate chunks
    chunks = chunk_blocks(sample_pdf_blocks)
    
    # Generate embeddings
    chunk_data = await service._generate_embeddings_for_chunks(
        chunks,
        job_id="test-job-id"
    )
    
    # Should have embeddings for all chunks
    assert len(chunk_data) == len(chunks)
    
    # Each should have chunk and embedding
    for chunk, embedding in chunk_data:
        assert chunk.content is not None
        assert len(embedding) == 768
    
    await service.close()


def test_chunk_indices_are_sequential(sample_pdf_blocks):
    """Test that chunk indices are always sequential starting from 0."""
    chunks = chunk_blocks(sample_pdf_blocks)
    
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_index == i


def test_chunks_have_required_fields(sample_pdf_blocks):
    """Test that all chunks have required fields."""
    chunks = chunk_blocks(sample_pdf_blocks)
    
    for chunk in chunks:
        assert isinstance(chunk.chunk_index, int)
        assert isinstance(chunk.content, str)
        assert len(chunk.content) > 0
        assert isinstance(chunk.heading_path, str)  # Can be empty
        assert chunk.page_number is None or isinstance(chunk.page_number, int)
        assert isinstance(chunk.metadata, dict)
