"""Pytest configuration and fixtures."""
import pytest
from typing import List


@pytest.fixture
def mock_ollama_embeddings(monkeypatch):
    """Mock OllamaEmbeddings to return fake 768-dim vectors."""
    from app.ai.embeddings import OllamaEmbeddings
    
    async def mock_embed_text(self, text: str) -> List[float]:
        """Return fake 768-dimensional embedding."""
        return [0.1] * 768
    
    async def mock_embed_batch(self, texts: List[str]) -> List[List[float]]:
        """Return fake embeddings for batch."""
        return [[0.1] * 768 for _ in texts]
    
    monkeypatch.setattr(OllamaEmbeddings, 'embed_text', mock_embed_text)
    monkeypatch.setattr(OllamaEmbeddings, 'embed_batch', mock_embed_batch)


@pytest.fixture
def sample_pdf_blocks():
    """Sample parsed PDF blocks for testing."""
    from app.ingestion.chunker import Block
    
    return [
        Block(kind="heading", text="Introduction", level=1, page=1),
        Block(kind="paragraph", text="This is the first paragraph of the document.", page=1),
        Block(kind="paragraph", text="This is the second paragraph with more content.", page=1),
        Block(kind="heading", text="Methods", level=1, page=2),
        Block(kind="paragraph", text="The methodology section describes the approach.", page=2),
        Block(kind="table", text="| Column1 | Column2 |\n|---------|----------|\n| Value1  | Value2   |", page=2),
    ]
