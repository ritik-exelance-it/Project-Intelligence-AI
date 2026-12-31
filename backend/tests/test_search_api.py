"""Integration tests for search API endpoint."""
from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
import pytest

from app.ai.embeddings import EmbeddingError
from app.api.deps import get_db
from app.core import security as security_module
from app.core.supabase import get_supabase
from app.main import app
from tests.test_reviews import TEST_KID, _public_jwk

client = TestClient(app)


class _FakeSearchDB:
    """Minimal fake database for search endpoint tests."""
    
    def __init__(self) -> None:
        self.profiles = {
            "user-1": {"id": "user-1", "email": "user-1@example.test", "is_active": True, "role": "user"},
            "rate-limit-test-user": {"id": "rate-limit-test-user", "email": "rate-limit-test-user@example.test", "is_active": True, "role": "user"},
            "empty-results-user": {"id": "empty-results-user", "email": "empty-results-user@example.test", "is_active": True, "role": "user"},
        }
        self.rpc_response: list[dict[str, Any]] = []
        self.rpc_error: Exception | None = None
    
    def table(self, name: str) -> Any:
        """Return a mock table that handles profile lookups."""
        mock = Mock()
        
        def select(*args: Any, **kwargs: Any) -> Any:
            select_mock = Mock()
            
            def eq(column: str, value: Any) -> Any:
                eq_mock = Mock()
                
                def limit(count: int) -> Any:
                    limit_mock = Mock()
                    
                    def execute() -> SimpleNamespace:
                        # Return profile data for user lookup
                        if name == "profiles" and column == "id":
                            profile = self.profiles.get(value)
                            return SimpleNamespace(data=[profile] if profile else [])
                        return SimpleNamespace(data=[])
                    
                    limit_mock.execute = execute
                    return limit_mock
                
                eq_mock.limit = limit
                return eq_mock
            
            select_mock.eq = eq
            return select_mock
        
        mock.select = select
        return mock
    
    def rpc(self, _name: str, _params: dict[str, Any]) -> Any:
        """Mock RPC call."""
        mock = Mock()
        mock.execute.return_value = SimpleNamespace(data=self.rpc_response)
        if self.rpc_error is not None:
            mock.execute.side_effect = self.rpc_error
        return mock


@pytest.fixture
def search_env(monkeypatch: pytest.MonkeyPatch):
    """Set up test environment with mocked database and auth."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwks_data = {"keys": [_public_jwk(private_key, TEST_KID)]}
    jwks_client = jwt.PyJWKClient(
        "https://jwks.example.test",
        cache_keys=True,
        cache_jwk_set=True,
        lifespan=300,
        timeout=1,
    )
    monkeypatch.setattr(jwks_client, "fetch_data", lambda: jwks_data)
    monkeypatch.setattr(security_module, "jwks_client", jwks_client)
    
    db = _FakeSearchDB()
    
    app.dependency_overrides[get_supabase] = lambda: db
    app.dependency_overrides[get_db] = lambda: db
    
    def make_headers(user_id: str) -> dict[str, str]:
        token = jwt.encode(
            {
                "sub": user_id,
                "email": f"{user_id}@example.test",
                "aud": "authenticated",
                "iss": security_module.SUPABASE_AUTH_ISSUER,
                "exp": int(time.time()) + 3600,
            },
            private_key,
            algorithm="ES256",
            headers={"kid": TEST_KID},
        )
        return {"Authorization": f"Bearer {token}"}
    
    yield SimpleNamespace(db=db, make_headers=make_headers)
    app.dependency_overrides.pop(get_supabase, None)
    app.dependency_overrides.pop(get_db, None)


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_requires_authentication(mock_embeddings_class, search_env):
    """Search endpoint should require authentication."""
    response = client.post(
        "/api/v1/search",
        json={"query": "test query"},
    )
    
    assert response.status_code == 401


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_with_valid_query(mock_embeddings_class, search_env):
    """Search should return results for valid authenticated query."""
    # Mock embeddings
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    # Mock search results
    chunk_id = str(uuid4())
    doc_id = str(uuid4())
    search_env.db.rpc_response = [
        {
            "chunk_id": chunk_id,
            "document_id": doc_id,
            "version_id": str(uuid4()),
            "project_id": str(uuid4()),
            "project_name": "Test Project",
            "document_title": "Test Document",
            "filename": "test.pdf",
            "heading_path": "Section 1",
            "page_number": 1,
            "chunk_index": 0,
            "content": "Test content",
            "metadata": {},
            "vector_rank": 1,
            "keyword_rank": 2,
            "rrf_score": 0.05,
        }
    ]
    
    response = client.post(
        "/api/v1/search",
        json={"query": "test query"},
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 200
    body = response.json()
    assert body["query"] == "test query"
    assert body["total"] == 1
    assert len(body["results"]) == 1
    result = body["results"][0]
    assert result["chunk_id"] == chunk_id
    assert result["document_id"] == doc_id
    assert result["content"] == "Test content"
    assert result["vector_rank"] == 1
    assert result["keyword_rank"] == 2


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_validates_query_length(mock_embeddings_class, search_env):
    """Search should reject queries that are too long."""
    response = client.post(
        "/api/v1/search",
        json={"query": "a" * 2001},  # Over 2000 char limit
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 422


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_validates_query_not_empty(mock_embeddings_class, search_env):
    """Search should reject empty or whitespace-only queries."""
    response = client.post(
        "/api/v1/search",
        json={"query": "   "},
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 422


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_with_project_filter(mock_embeddings_class, search_env):
    """Search should accept project_ids filter."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    search_env.db.rpc_response = []
    
    project_id = str(uuid4())
    response = client.post(
        "/api/v1/search",
        json={"query": "test", "project_ids": [project_id]},
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 200


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_with_document_filter(mock_embeddings_class, search_env):
    """Search should accept document_ids filter."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    search_env.db.rpc_response = []
    
    doc_id = str(uuid4())
    response = client.post(
        "/api/v1/search",
        json={"query": "test", "document_ids": [doc_id]},
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 200


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_validates_limit_range(mock_embeddings_class, search_env):
    """Search should enforce limit range (1-20)."""
    # Too low
    response = client.post(
        "/api/v1/search",
        json={"query": "test", "limit": 0},
        headers=search_env.make_headers("user-1"),
    )
    assert response.status_code == 422
    
    # Too high
    response = client.post(
        "/api/v1/search",
        json={"query": "test", "limit": 21},
        headers=search_env.make_headers("user-1"),
    )
    assert response.status_code == 422


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_returns_503_on_embedding_error(mock_embeddings_class, search_env):
    """Search should return 503 when Ollama is unavailable."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.side_effect = EmbeddingError("Connection failed")
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    response = client.post(
        "/api/v1/search",
        json={"query": "test query"},
        headers=search_env.make_headers("user-1"),
    )
    
    assert response.status_code == 503
    body = response.json()
    assert "unavailable" in body["detail"].lower()


@patch("app.api.v1.endpoints.search.logger.error")
@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_returns_503_on_database_error(
    mock_embeddings_class,
    mock_logger_error,
    search_env,
):
    """Database/RPC errors should return a safe 503 without logging secrets."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    search_env.db.rpc_error = RuntimeError("secret-db-url-token")

    response = client.post(
        "/api/v1/search",
        json={"query": "test query"},
        headers=search_env.make_headers("user-1"),
    )

    assert response.status_code == 503
    assert response.json() == {"detail": "Search service temporarily unavailable"}
    mock_logger_error.assert_called_once()
    logged = mock_logger_error.call_args.kwargs
    assert logged["error_type"] == "RuntimeError"
    assert "secret-db-url-token" not in str(logged)


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_closes_owned_embedding_client(mock_embeddings_class, search_env):
    """A per-search embedding client should be closed after the request."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    search_env.db.rpc_response = []

    response = client.post(
        "/api/v1/search",
        json={"query": "test query"},
        headers=search_env.make_headers("user-1"),
    )

    assert response.status_code == 200
    mock_embeddings.close.assert_called_once_with()


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_rate_limiting(mock_embeddings_class, search_env, monkeypatch: pytest.MonkeyPatch):
    """Search should enforce rate limiting (60 requests per minute)."""
    # Import the endpoint module to get its limiter instance
    from app.api.v1.endpoints import search
    from app.core.rate_limit import InMemoryRateLimiter
    
    # Replace the search_limiter with a fresh one for this test
    fresh_limiter = InMemoryRateLimiter(max_requests=60, window_seconds=60)
    monkeypatch.setattr(search, "search_limiter", fresh_limiter)
    
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    search_env.db.rpc_response = []
    
    # Make 60 successful requests
    for _ in range(60):
        response = client.post(
            "/api/v1/search",
            json={"query": "test"},
            headers=search_env.make_headers("rate-limit-test-user"),
        )
        assert response.status_code == 200
    
    # 61st request should be rate limited
    response = client.post(
        "/api/v1/search",
        json={"query": "test"},
        headers=search_env.make_headers("rate-limit-test-user"),
    )
    assert response.status_code == 429
    assert "Retry-After" in response.headers


@patch("app.rag.retrievers.hybrid.OllamaEmbeddings")
def test_search_with_empty_results(mock_embeddings_class, search_env):
    """Search should handle empty result sets gracefully."""
    mock_embeddings = Mock()
    mock_embeddings.embed_batch.return_value = [[0.1] * 768]
    mock_embeddings.client = Mock()
    mock_embeddings.client.timeout = 15.0
    mock_embeddings_class.return_value = mock_embeddings
    
    search_env.db.rpc_response = []
    
    response = client.post(
        "/api/v1/search",
        json={"query": "nonexistent"},
        headers=search_env.make_headers("empty-results-user"),
    )
    
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 0
    assert body["results"] == []
