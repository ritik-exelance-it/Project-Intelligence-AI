"""Tests for authentication endpoints."""
import jwt
import pytest
from fastapi.testclient import TestClient
from app.core.config import settings
from app.main import app

client = TestClient(app)


def test_health_check():
    """Test health check endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_root_endpoint():
    """Test root endpoint."""
    response = client.get("/")
    assert response.status_code == 200
    assert "message" in response.json()
    assert "version" in response.json()


def test_verify_endpoint_without_token():
    """Test verify endpoint without authentication token."""
    response = client.post("/api/v1/auth/verify")
    assert response.status_code == 401


def test_me_endpoint_without_token():
    """Test me endpoint without authentication token."""
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_me_endpoint_with_token_missing_email():
    """Test that an authenticated token without an email is rejected."""
    token = jwt.encode(
        {"sub": "test-user", "aud": "authenticated"},
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token: missing email"
