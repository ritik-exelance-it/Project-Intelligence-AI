"""Tests for API rate limits, CORS, security headers, and docs exposure."""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import create_app


def test_upload_rate_limit_rejects_excess_requests_before_parsing(monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_RATE_LIMIT_PER_MINUTE", 1)

    with TestClient(create_app()) as client:
        headers = {"Origin": "http://localhost:3000"}
        first_response = client.post(
            "/api/v1/documents/upload",
            headers=headers,
        )
        limited_response = client.post(
            "/api/v1/documents/upload",
            headers=headers,
        )

    assert first_response.status_code == 401
    assert limited_response.status_code == 429
    assert limited_response.headers["retry-after"]
    assert (
        limited_response.headers["access-control-allow-origin"]
        == "http://localhost:3000"
    )
    assert limited_response.headers["x-content-type-options"] == "nosniff"


def test_cors_allows_required_headers_and_rejects_unlisted_headers():
    with TestClient(create_app()) as client:
        allowed = client.options(
            "/api/v1/documents/upload",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        rejected = client.options(
            "/api/v1/documents/upload",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "x-unlisted",
            },
        )

    assert allowed.status_code == 200
    assert "POST" in allowed.headers["access-control-allow-methods"]
    assert "authorization" in allowed.headers["access-control-allow-headers"].lower()
    assert rejected.status_code == 400


def test_security_headers_and_production_docs_policy():
    with TestClient(create_app(environment="production")) as client:
        health = client.get("/health")
        docs = client.get("/docs")
        redoc = client.get("/redoc")
        openapi = client.get("/openapi.json")

    assert health.status_code == 200
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert health.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )
    assert health.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    assert docs.status_code == redoc.status_code == openapi.status_code == 404


def test_development_docs_remain_available():
    with TestClient(create_app(environment="development")) as client:
        response = client.get("/docs")

    assert response.status_code == 200


def test_upload_rejects_declared_oversized_body_before_auth_or_parsing():
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/documents/upload",
            content=b"small",
            headers={
                "Content-Length": str(settings.max_file_size_bytes + 1),
                "Content-Type": "multipart/form-data",
            },
        )

    assert response.status_code == 413
    assert response.json()["detail"] == "Upload exceeds the maximum file size"
