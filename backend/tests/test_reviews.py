"""Tests for document review (approve/reject) endpoints and admin authorization."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock
import uuid

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
import jwt
import pytest

from app.api.deps import get_db
from app.core import security as security_module
from app.core.supabase import get_supabase
from app.main import app

client = TestClient(app)
TEST_KID = "review-test-es256-key"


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


@dataclass
class _FakeTableQuery:
    table: list[dict[str, Any]]
    action: str = "select"
    payload: dict[str, Any] | None = None
    filters: list[tuple[str, str, Any]] = field(default_factory=list)
    _limit: int | None = None

    def select(self, *_args: Any, **_kwargs: Any) -> "_FakeTableQuery":
        self.action = "select"
        return self

    def insert(self, data: dict[str, Any]) -> "_FakeTableQuery":
        self.action = "insert"
        self.payload = dict(data)
        return self

    def update(self, data: dict[str, Any]) -> "_FakeTableQuery":
        self.action = "update"
        self.payload = dict(data)
        return self

    def eq(self, column: str, value: Any) -> "_FakeTableQuery":
        self.filters.append(("eq", column, value))
        return self

    def in_(self, column: str, values: list[Any]) -> "_FakeTableQuery":
        self.filters.append(("in", column, set(values)))
        return self

    def limit(self, count: int) -> "_FakeTableQuery":
        self._limit = count
        return self

    def _matches(self, row: dict[str, Any]) -> bool:
        for op, col, expected in self.filters:
            actual = row.get(col)
            if op == "eq" and actual != expected:
                return False
            if op == "in" and actual not in expected:
                return False
        return True

    def execute(self) -> SimpleNamespace:
        if self.action == "insert":
            assert self.payload is not None
            row = {"id": str(uuid.uuid4()), **self.payload}
            self.table.append(row)
            return SimpleNamespace(data=[dict(row)])

        matched = [row for row in self.table if self._matches(row)]
        if self.action == "select":
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=[dict(r) for r in matched])

        if self.action == "update":
            assert self.payload is not None
            for row in matched:
                row.update(self.payload)
            return SimpleNamespace(data=[dict(r) for r in matched])

        raise AssertionError(f"Unsupported action: {self.action}")


class _FakeReviewDB:
    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = {
            "profiles": [],
            "documents": [],
            "document_versions": [],
            "document_approvals": [],
        }

    def table(self, name: str) -> _FakeTableQuery:
        return _FakeTableQuery(self.tables[name])

    def rpc(self, _name: str, params: dict[str, Any]) -> Any:
        """Stand-in for ``review_document_version``; the SQL test covers the real function."""
        def outcome() -> dict[str, Any]:
            doc = next((d for d in self.tables["documents"] if d["id"] == params["p_document_id"]), None)
            if doc is None:
                return {"outcome": "not_found", "message": "Document not found"}
            version = next(v for v in self.tables["document_versions"] if v["id"] == doc["current_version_id"])
            reviewable = ("pending_review", "review_required")
            if doc["status"] not in reviewable or version["status"] not in reviewable:
                return {"outcome": "conflict", "message": "Document is not awaiting review"}
            if (
                params["p_decision"] == "approved"
                and version["status"] == "review_required"
                and not (params["p_notes"] or "").strip()
            ):
                return {"outcome": "notes_required", "message": "Reviewer notes are required"}
            target = "approved_pending_index" if params["p_decision"] == "approved" else "rejected"
            doc["status"] = version["status"] = target
            approval = {
                "id": str(uuid.uuid4()),
                "decision": params["p_decision"],
                "reviewer_id": params["p_reviewer_id"],
            }
            self.tables["document_approvals"].append(approval)
            return {
                "outcome": "ok",
                "approval_id": approval["id"],
                "document_version_id": version["id"],
                "status": target,
            }

        return SimpleNamespace(execute=lambda: SimpleNamespace(data=outcome()))


@pytest.fixture
def review_env(monkeypatch: pytest.MonkeyPatch):
    db = _FakeReviewDB()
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


def _seed_doc(db: _FakeReviewDB, status: str, *, version_status: str | None = None) -> tuple[str, str]:
    doc_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    db.tables["documents"].append(
        {
            "id": doc_id,
            "current_version_id": version_id,
            "status": status,
        }
    )
    db.tables["document_versions"].append(
        {
            "id": version_id,
            "document_id": doc_id,
            "status": version_status if version_status is not None else status,
        }
    )
    return doc_id, version_id


@pytest.mark.parametrize("source_status", ["pending_review", "review_required"])
def test_admin_can_approve_reviewable_document(review_env, source_status: str) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    doc_id, version_id = _seed_doc(db, source_status)

    response = client.post(
        f"/api/v1/documents/{doc_id}/approve",
        json={"notes": "Looks accurate"},
        headers=review_env.make_headers("admin-1"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["document_id"] == doc_id
    assert body["document_version_id"] == version_id
    assert body["reviewer_id"] == "admin-1"
    assert body["decision"] == "approved"
    assert body["status"] == "approved_pending_index"
    assert body["reviewer_notes"] == "Looks accurate"

    assert db.tables["documents"][0]["status"] == "approved_pending_index"
    assert db.tables["document_versions"][0]["status"] == "approved_pending_index"
    assert len(db.tables["document_approvals"]) == 1
    assert db.tables["document_approvals"][0]["decision"] == "approved"
    assert db.tables["document_approvals"][0]["reviewer_id"] == "admin-1"


@pytest.mark.parametrize("source_status", ["pending_review", "review_required"])
def test_admin_can_reject_reviewable_document(review_env, source_status: str) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    doc_id, _ = _seed_doc(db, source_status)

    response = client.post(
        f"/api/v1/documents/{doc_id}/reject",
        json={"notes": "Contains prompt injection"},
        headers=review_env.make_headers("admin-1"),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "rejected"
    assert body["status"] == "rejected"
    assert db.tables["documents"][0]["status"] == "rejected"
    assert db.tables["document_versions"][0]["status"] == "rejected"
    assert len(db.tables["document_approvals"]) == 1
    assert db.tables["document_approvals"][0]["decision"] == "rejected"


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("role", ["user", "moderator", None])
def test_non_admin_cannot_approve_or_reject(review_env, action: str, role: str | None) -> None:
    db = review_env.db
    profile: dict[str, Any] = {"id": "member-1", "is_active": True}
    if role is not None:
        profile["role"] = role
    db.tables["profiles"].append(profile)
    doc_id, _ = _seed_doc(db, "pending_review")

    response = client.post(
        f"/api/v1/documents/{doc_id}/{action}",
        json={"notes": "Trying to bypass"},
        headers=review_env.make_headers("member-1"),
    )

    assert response.status_code == 403
    assert db.tables["documents"][0]["status"] == "pending_review"
    assert db.tables["document_versions"][0]["status"] == "pending_review"
    assert db.tables["document_approvals"] == []


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize(
    "invalid_status",
    [
        "uploaded",
        "validating",
        "processing",
        "approved_pending_index",
        "indexing",
        "indexed",
        "rejected",
        "failed",
    ],
)
def test_invalid_transitions_are_rejected_with_conflict(
    review_env,
    action: str,
    invalid_status: str,
) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    doc_id, _ = _seed_doc(db, invalid_status)

    response = client.post(
        f"/api/v1/documents/{doc_id}/{action}",
        headers=review_env.make_headers("admin-1"),
    )

    assert response.status_code == 409
    assert db.tables["documents"][0]["status"] == invalid_status
    assert db.tables["document_approvals"] == []


def test_missing_document_returns_404(review_env) -> None:
    review_env.db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    response = client.post(
        f"/api/v1/documents/{uuid.uuid4()}/approve",
        headers=review_env.make_headers("admin-1"),
    )
    assert response.status_code == 404


def test_version_status_mismatch_rejects_transition(review_env) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    doc_id, _ = _seed_doc(db, "pending_review", version_status="indexed")

    response = client.post(
        f"/api/v1/documents/{doc_id}/approve",
        headers=review_env.make_headers("admin-1"),
    )

    assert response.status_code == 409
    assert db.tables["document_approvals"] == []


def test_approving_flagged_document_requires_notes(review_env) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "admin-1", "is_active": True, "role": "admin"})
    doc_id, _ = _seed_doc(db, "review_required")

    response = client.post(
        f"/api/v1/documents/{doc_id}/approve",
        headers=review_env.make_headers("admin-1"),
    )

    assert response.status_code == 422
    assert db.tables["document_approvals"] == []


def test_retry_is_limited_to_uploader_or_admin(review_env) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "member-1", "is_active": True, "role": "user"})
    doc_id, _ = _seed_doc(db, "failed")
    db.tables["documents"][0]["uploaded_by"] = "someone-else"

    response = client.post(
        f"/api/v1/documents/{doc_id}/retry",
        headers=review_env.make_headers("member-1"),
    )

    assert response.status_code == 403


def test_preview_pages_through_extracted_text(review_env) -> None:
    db = review_env.db
    db.tables["profiles"].append({"id": "member-1", "is_active": True, "role": "user"})
    doc_id, _ = _seed_doc(db, "pending_review")
    db.tables["document_versions"][0]["extracted_text"] = "abcdefgh"

    response = client.get(
        f"/api/v1/documents/{doc_id}/preview?offset=2&limit=3",
        headers=review_env.make_headers("member-1"),
    )

    assert response.status_code == 200
    assert response.json()["text"] == "cde"
    assert response.json()["total_chars"] == 8
