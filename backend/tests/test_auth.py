"""Tests for authentication endpoints."""
import base64
import jwt
import pytest
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from app.core import security as security_module
from app.core.config import settings
from app.core.supabase import get_supabase
from app.main import app

client = TestClient(app)
TEST_KID = "test-es256-key"


@pytest.fixture
def profile_db():
    db = Mock()
    app.dependency_overrides[get_supabase] = lambda: db
    yield db
    app.dependency_overrides.pop(get_supabase, None)


@pytest.fixture
def token_signing_key(monkeypatch: pytest.MonkeyPatch):
    private_key = ec.generate_private_key(ec.SECP256R1())
    jwks_data = {"keys": [_public_jwk(private_key, TEST_KID)]}
    jwks_client = jwt.PyJWKClient(
        "https://jwks.example.test",
        cache_keys=True,
        cache_jwk_set=True,
        lifespan=300,
        timeout=1,
    )
    fetch_count = {"count": 0}

    def fetch_data():
        fetch_count["count"] += 1
        return jwks_data

    monkeypatch.setattr(jwks_client, "fetch_data", fetch_data)
    monkeypatch.setattr(security_module, "jwks_client", jwks_client)
    return SimpleNamespace(
        private_key=private_key,
        jwks_data=jwks_data,
        fetch_count=fetch_count,
    )


def _public_jwk(private_key: ec.EllipticCurvePrivateKey, kid: str) -> dict[str, str]:
    public_numbers = private_key.public_key().public_numbers()

    def encode_coordinate(value: int) -> str:
        raw = value.to_bytes(32, byteorder="big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    return {
        "kty": "EC",
        "crv": "P-256",
        "x": encode_coordinate(public_numbers.x),
        "y": encode_coordinate(public_numbers.y),
        "kid": kid,
        "use": "sig",
        "alg": "ES256",
    }


def _token(
    user_id: str,
    private_key: ec.EllipticCurvePrivateKey,
    kid: str = TEST_KID,
    **claims: Any,
) -> str:
    payload = {
        "sub": user_id,
        "email": f"{user_id}@example.test",
        "aud": "authenticated",
        "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
        "exp": int(time.time()) + 3600,
    }
    payload.update(claims)
    return jwt.encode(
        payload,
        private_key,
        algorithm="ES256",
        headers={"kid": kid},
    )


def _set_profile_response(db: Mock, profile: dict[str, object] | None) -> None:
    query = db.table.return_value.select.return_value.eq.return_value.limit.return_value
    query.execute.return_value = SimpleNamespace(
        data=[profile] if profile is not None else []
    )


def _auth_headers(
    user_id: str,
    private_key: ec.EllipticCurvePrivateKey,
    **claims: Any,
) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(user_id, private_key, **claims)}"}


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


def test_me_endpoint_with_token_missing_email(token_signing_key):
    """Test that an authenticated token without an email is rejected."""
    token = _token(
        "test-user",
        token_signing_key.private_key,
        email=None,
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token: missing email"


@pytest.mark.parametrize("user_id", ["user-a", "user-b"])
def test_profile_lookup_is_scoped_to_token_subject(
    profile_db: Mock,
    token_signing_key,
    user_id: str,
):
    """Each user's token must select only that user's profile."""
    _set_profile_response(profile_db, {"id": user_id, "is_active": True})

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers(user_id, token_signing_key.private_key),
    )

    assert response.status_code == 200
    assert response.json()["id"] == user_id
    profile_db.table.assert_called_once_with("profiles")
    profile_db.table.return_value.select.return_value.eq.assert_called_once_with(
        "id", user_id
    )


def test_inactive_profile_rejects_valid_token(profile_db: Mock, token_signing_key):
    """A signed, unexpired token cannot be used after profile deactivation."""
    _set_profile_response(profile_db, {"id": "inactive-user", "is_active": False})

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("inactive-user", token_signing_key.private_key),
    )

    assert response.status_code == 403


def test_missing_profile_fails_closed(profile_db: Mock, token_signing_key):
    """A valid token without a matching profile is rejected."""
    _set_profile_response(profile_db, None)

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("missing-profile", token_signing_key.private_key),
    )

    assert response.status_code == 403


def test_wrong_issuer_rejects_valid_signature(profile_db: Mock, token_signing_key):
    """A correctly signed token from another issuer is rejected."""
    _set_profile_response(profile_db, {"id": "user-a", "is_active": True})

    response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers(
            "user-a",
            token_signing_key.private_key,
            iss="https://attacker.example/auth/v1",
        ),
    )

    assert response.status_code == 401


def test_expired_token_is_rejected(token_signing_key):
    token = _token(
        "user-a",
        token_signing_key.private_key,
        exp=int(time.time()) - 1,
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401


def test_tampered_token_is_rejected(token_signing_key):
    token = _token("user-a", token_signing_key.private_key)
    header, payload, signature = token.split(".")
    tampered_token = f"{header}.{payload}.{signature[:-1]}{'A' if signature[-1] != 'A' else 'B'}"

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tampered_token}"},
    )

    assert response.status_code == 401


def test_wrong_signing_key_is_rejected(profile_db: Mock, token_signing_key):
    wrong_key = ec.generate_private_key(ec.SECP256R1())
    token = _token("user-a", wrong_key)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    profile_db.table.assert_not_called()


def test_hs256_token_is_rejected_without_fetching_jwks(
    profile_db: Mock,
    token_signing_key,
):
    payload = {
        "sub": "user-a",
        "email": "user-a@example.test",
        "aud": "authenticated",
        "iss": f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
        "exp": int(time.time()) + 3600,
    }
    token = jwt.encode(
        payload,
        "test-only-hs256-secret-long-enough-for-sha256",
        algorithm="HS256",
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert token_signing_key.fetch_count["count"] == 0
    profile_db.table.assert_not_called()


def test_jwks_keys_are_cached(profile_db: Mock, token_signing_key):
    _set_profile_response(profile_db, {"id": "user-a", "is_active": True})

    for _ in range(2):
        response = client.get(
            "/api/v1/auth/me",
            headers=_auth_headers("user-a", token_signing_key.private_key),
        )
        assert response.status_code == 200

    assert token_signing_key.fetch_count["count"] == 1


def test_new_kid_refreshes_jwks_after_key_rotation(profile_db: Mock, token_signing_key):
    _set_profile_response(profile_db, {"id": "user-a", "is_active": True})
    first_response = client.get(
        "/api/v1/auth/me",
        headers=_auth_headers("user-a", token_signing_key.private_key),
    )
    assert first_response.status_code == 200

    rotated_key = ec.generate_private_key(ec.SECP256R1())
    token_signing_key.jwks_data["keys"] = [_public_jwk(rotated_key, "rotated-key")]
    rotated_token = _token(
        "user-a",
        rotated_key,
        kid="rotated-key",
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {rotated_token}"},
    )

    assert response.status_code == 200
    assert token_signing_key.fetch_count["count"] == 2


def test_jwks_connection_failure_rejects_token(
    profile_db: Mock,
    token_signing_key,
    monkeypatch: pytest.MonkeyPatch,
):
    def fail_fetch():
        raise jwt.PyJWKClientConnectionError("JWKS unavailable")

    monkeypatch.setattr(security_module.jwks_client, "fetch_data", fail_fetch)
    token = _token("user-a", token_signing_key.private_key)

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 503
    profile_db.table.assert_not_called()
