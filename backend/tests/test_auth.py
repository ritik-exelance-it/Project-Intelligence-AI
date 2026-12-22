"""Tests for authentication endpoints."""
import jwt
import pytest
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
from fastapi.testclient import TestClient
from app.core.config import settings
from app.core.supabase import get_supabase
from app.main import app

client = TestClient(app)


@pytest.fixture
def profile_db():
    db = Mock()
    app.dependency_overrides[get_supabase] = lambda: db
    yield db
    app.dependency_overrides.pop(get_supabase, None)


def _token(user_id: str, **claims: Any) -> str:
    payload = {
        "sub": user_id,
        "email": f"{user_id}@example.test",
        "aud": "authenticated",
        "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
        "exp": int(time.time()) + 3600,
    }
    payload.update(claims)
    return jwt.encode(payload, settings.SUPABASE_JWT_SECRET, algorithm="HS256")


def _set_profile_response(db: Mock, profile: dict[str, object] | None) -> None:
    query = db.table.return_value.select.return_value.eq.return_value.limit.return_value
    query.execute.return_value = SimpleNamespace(
        data=[profile] if profile is not None else []
    )


def _auth_headers(user_id: str, **claims: Any) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(user_id, **claims)}"}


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
        {
            "sub": "test-user",
            "aud": "authenticated",
            "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
            "exp": int(time.time()) + 3600,
        },
        settings.SUPABASE_JWT_SECRET,
        algorithm="HS256",
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token: missing email"


@pytest.mark.parametrize("user_id", ["user-a", "user-b"])
def test_profile_lookup_is_scoped_to_token_subject(profile_db: Mock, user_id: str):
    """Each user's token must select only that user's profile."""
    _set_profile_response(profile_db, {"id": user_id, "is_active": True})

    response = client.get("/api/v1/auth/me", headers=_auth_headers(user_id))

    assert response.status_code == 200
    assert response.json()["id"] == user_id
    profile_db.table.assert_called_once_with("profiles")
    profile_db.table.return_value.select.return_value.eq.assert_called_once_with(
        "id", user_id
    )


def test_inactive_profile_rejects_valid_token(profile_db: Mock):
    """A signed, unexpired token cannot be used after profile deactivation."""
    _set_profile_response(profile_db, {"id": "inactive-user", "is_active": False})

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("inactive-user"),
    )

    assert response.status_code == 403


def test_missing_profile_fails_closed(profile_db: Mock):
    """A valid token without a matching profile is rejected."""
    _set_profile_response(profile_db, None)

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("missing-profile"),
    )

    assert response.status_code == 403


def test_wrong_issuer_rejects_valid_signature(profile_db: Mock):
    """A correctly signed token from another issuer is rejected."""
    _set_profile_response(profile_db, {"id": "user-a", "is_active": True})

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("user-a", iss="https://attacker.example/auth/v1"),
    )

    assert response.status_code == 401


def test_expired_token_is_rejected():
    token = _token("user-a", exp=int(time.time()) - 1)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_tampered_token_is_rejected():
    token = _token("user-a")
    header, payload, signature = token.split(".")
    tampered_token = f"{header}.{payload}.{signature[:-1]}{'A' if signature[-1] != 'A' else 'B'}"

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tampered_token}"},
    )

    assert response.status_code == 401
