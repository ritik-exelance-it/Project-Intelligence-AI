"""Ollama embeddings client."""
from __future__ import annotations

import math
from typing import Any, Sequence

import httpx

from app.core.config import settings

EMBEDDING_DIMENSION = 768  # matches document_chunks.embedding VECTOR(768)


class EmbeddingError(Exception):
    """Temporary failure: worth retrying."""


class InvalidEmbeddingError(EmbeddingError):
    """Wrong model or bad output: retrying will not help."""


class OllamaEmbeddings:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = (base_url or settings.OLLAMA_BASE_URL).rstrip("/")
        self.model = model or settings.OLLAMA_EMBEDDING_MODEL
        # Shorter than the job lease, so a hung server cannot outlive it.
        self.client = client or httpx.Client(timeout=120.0)

    def close(self) -> None:
        self.client.close()

    def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed all texts in one request, in order."""
        try:
            response = self.client.post(
                f"{self.base_url}/api/embed",
                # truncate=False: fail loudly instead of silently dropping text.
                json={"model": self.model, "input": list(texts), "truncate": False},
            )
            response.raise_for_status()
            vectors = response.json().get("embeddings")
        except (httpx.HTTPError, ValueError) as exc:
            raise EmbeddingError(f"Embedding request failed: {exc}") from exc

        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise InvalidEmbeddingError("Embedding server returned the wrong number of vectors")
        for vector in vectors:
            self._validate(vector)
        return vectors

    @staticmethod
    def _validate(vector: Any) -> None:
        if not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSION:
            raise InvalidEmbeddingError(
                f"Expected a {EMBEDDING_DIMENSION}-dimension embedding; check the model name"
            )
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector):
            raise InvalidEmbeddingError("Embedding contains a non-finite value")
