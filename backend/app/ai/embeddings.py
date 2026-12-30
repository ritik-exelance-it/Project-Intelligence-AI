"""Ollama embeddings client."""
from __future__ import annotations

import httpx
import math
from typing import List

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class EmbeddingError(Exception):
    """Base exception for embedding errors."""
    pass


class OllamaConnectionError(EmbeddingError):
    """Failed to connect to Ollama."""
    retriable = True


class InvalidEmbeddingError(EmbeddingError):
    """Embedding has wrong dimensions or invalid values."""
    retriable = False


class OllamaEmbeddings:
    """Client for generating embeddings via Ollama."""
    
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        expected_dimension: int = 768,
    ):
        self.base_url = base_url or settings.OLLAMA_BASE_URL
        self.model = model or settings.OLLAMA_EMBEDDING_MODEL
        self.expected_dimension = expected_dimension
        self.client = httpx.AsyncClient(timeout=60.0)
    
    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
    
    async def embed_text(self, text: str) -> List[float]:
        """
        Generate embedding for single text.
        
        Args:
            text: Text to embed
            
        Returns:
            List of floats with length equal to expected_dimension (default 768)
            
        Raises:
            OllamaConnectionError: If connection to Ollama fails
            InvalidEmbeddingError: If embedding has wrong dimensions or invalid values
        """
        embeddings = await self.embed_batch([text])
        return embeddings[0]
    
    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        
        Args:
            texts: List of texts to embed
            
        Returns:
            List of embeddings, each with length equal to expected_dimension
            
        Raises:
            OllamaConnectionError: If connection to Ollama fails
            InvalidEmbeddingError: If any embedding has wrong dimensions or invalid values
        """
        if not texts:
            return []
        
        embeddings: List[List[float]] = []
        
        for text in texts:
            try:
                # Use POST /api/embed endpoint (not /api/embeddings)
                response = await self.client.post(
                    f"{self.base_url}/api/embed",
                    json={
                        "model": self.model,
                        "input": text,
                        "truncate": False,  # Don't truncate, fail if too long
                    },
                )
                response.raise_for_status()
                data = response.json()
                
                embedding = data.get("embeddings")
                if not embedding:
                    raise InvalidEmbeddingError(
                        f"Ollama response missing 'embeddings' field"
                    )
                
                # Ollama returns array of arrays for batch, take first
                if isinstance(embedding[0], list):
                    embedding = embedding[0]
                
                # Validate embedding
                self.validate_embedding(embedding)
                embeddings.append(embedding)
                
                logger.debug(
                    "embedding_generated",
                    text_length=len(text),
                    embedding_dim=len(embedding),
                )
                
            except httpx.HTTPError as e:
                logger.error(
                    "ollama_connection_error",
                    error=str(e),
                    base_url=self.base_url,
                    model=self.model,
                )
                raise OllamaConnectionError(
                    f"Failed to connect to Ollama at {self.base_url}: {e}"
                ) from e
            except InvalidEmbeddingError:
                raise
            except Exception as e:
                logger.error(
                    "embedding_generation_error",
                    error=str(e),
                    text_length=len(text),
                )
                raise EmbeddingError(f"Failed to generate embedding: {e}") from e
        
        return embeddings
    
    def validate_embedding(self, embedding: List[float]) -> None:
        """
        Verify embedding has correct dimensions and valid values.
        
        Checks:
        - Length is exactly expected_dimension (default 768)
        - All values are floats
        - No NaN or infinity values
        
        Args:
            embedding: Embedding vector to validate
            
        Raises:
            InvalidEmbeddingError: If validation fails
        """
        if not isinstance(embedding, list):
            raise InvalidEmbeddingError(
                f"Embedding must be a list, got {type(embedding).__name__}"
            )
        
        if len(embedding) != self.expected_dimension:
            raise InvalidEmbeddingError(
                f"Embedding dimension mismatch: expected {self.expected_dimension}, "
                f"got {len(embedding)}"
            )
        
        for i, value in enumerate(embedding):
            if not isinstance(value, (int, float)):
                raise InvalidEmbeddingError(
                    f"Embedding value at index {i} is not a number: "
                    f"{type(value).__name__}"
                )
            
            if math.isnan(value):
                raise InvalidEmbeddingError(
                    f"Embedding contains NaN at index {i}"
                )
            
            if math.isinf(value):
                raise InvalidEmbeddingError(
                    f"Embedding contains infinity at index {i}"
                )
        
        logger.debug(
            "embedding_validated",
            dimension=len(embedding),
        )
