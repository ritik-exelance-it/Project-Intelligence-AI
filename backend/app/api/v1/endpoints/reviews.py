"""Document review (approve/reject) endpoints."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from supabase import Client

from app.api.deps import get_admin_user, get_db
from app.core.logging import get_logger
from app.core.security import AuthUser

logger = get_logger(__name__)

router = APIRouter()

ALLOWED_REVIEW_SOURCE_STATUSES: tuple[str, ...] = ("pending_review", "review_required")
STATUS_APPROVED_PENDING_INDEX = "approved_pending_index"
STATUS_REJECTED = "rejected"


class ReviewDecisionRequest(BaseModel):
    """Optional reviewer payload for approving or rejecting a document version."""

    model_config = ConfigDict(extra="forbid")

    notes: Optional[str] = Field(None, max_length=2000)
    version_id: Optional[UUID] = None


class ReviewDecisionResponse(BaseModel):
    """Result returned after recording a review decision."""

    document_id: str
    document_version_id: str
    approval_id: str
    reviewer_id: str
    decision: Literal["approved", "rejected"]
    status: Literal["approved_pending_index", "rejected"]
    reviewer_notes: Optional[str] = None


def _apply_review_decision(
    *,
    db: Client,
    document_id: str,
    reviewer: AuthUser,
    decision: Literal["approved", "rejected"],
    target_status: Literal["approved_pending_index", "rejected"],
    payload: Optional[ReviewDecisionRequest],
) -> ReviewDecisionResponse:
    doc_result = (
        db.table("documents")
        .select("id,current_version_id,status")
        .eq("id", document_id)
        .limit(1)
        .execute()
    )
    docs = doc_result.data or []
    if not docs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    document = docs[0]
    doc_status = document.get("status")

    target_version_id = (
        str(payload.version_id)
        if payload is not None and payload.version_id is not None
        else document.get("current_version_id")
    )
    if not target_version_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document has no version available for review",
        )

    version_result = (
        db.table("document_versions")
        .select("id,document_id,status")
        .eq("id", target_version_id)
        .eq("document_id", document_id)
        .limit(1)
        .execute()
    )
    versions = version_result.data or []
    if not versions:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version not found",
        )
    version = versions[0]
    version_status = version.get("status")

    action = "approve" if decision == "approved" else "reject"
    if doc_status not in ALLOWED_REVIEW_SOURCE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot {action} document in status '{doc_status}'; "
                f"expected one of {', '.join(ALLOWED_REVIEW_SOURCE_STATUSES)}"
            ),
        )
    if version_status not in ALLOWED_REVIEW_SOURCE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition document version from status '{version_status}'; "
                f"expected one of {', '.join(ALLOWED_REVIEW_SOURCE_STATUSES)}"
            ),
        )

    # Conditional update prevents concurrent reviewers from double-transitioning.
    version_update = (
        db.table("document_versions")
        .update({"status": target_status})
        .eq("id", target_version_id)
        .eq("document_id", document_id)
        .in_("status", list(ALLOWED_REVIEW_SOURCE_STATUSES))
        .execute()
    )
    if not version_update.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document version status changed concurrently; please refresh and retry",
        )

    doc_update = (
        db.table("documents")
        .update({"status": target_status})
        .eq("id", document_id)
        .in_("status", list(ALLOWED_REVIEW_SOURCE_STATUSES))
        .execute()
    )
    if not doc_update.data:
        # Roll back version status if the parent document could not transition.
        db.table("document_versions").update({"status": version_status}).eq(
            "id", target_version_id
        ).execute()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document status changed concurrently; please refresh and retry",
        )

    notes = payload.notes if payload is not None else None
    approval_result = (
        db.table("document_approvals")
        .insert(
            {
                "document_version_id": target_version_id,
                "reviewer_id": reviewer.user_id,
                "decision": decision,
                "reviewer_notes": notes,
            }
        )
        .execute()
    )
    if not approval_result.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to record document approval decision",
        )
    approval_id = str(approval_result.data[0]["id"])

    logger.info(
        "document_reviewed",
        document_id=document_id,
        document_version_id=target_version_id,
        approval_id=approval_id,
        reviewer_id=reviewer.user_id,
        decision=decision,
        status=target_status,
    )

    return ReviewDecisionResponse(
        document_id=document_id,
        document_version_id=target_version_id,
        approval_id=approval_id,
        reviewer_id=reviewer.user_id,
        decision=decision,
        status=target_status,
        reviewer_notes=notes,
    )


@router.post(
    "/{document_id}/approve",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
)
async def approve_document(
    document_id: str,
    payload: Optional[ReviewDecisionRequest] = Body(default=None),
    admin_user: AuthUser = Depends(get_admin_user),
    db: Client = Depends(get_db),
) -> ReviewDecisionResponse:
    """Approve a document version in ``pending_review`` or ``review_required``."""
    return _apply_review_decision(
        db=db,
        document_id=document_id,
        reviewer=admin_user,
        decision="approved",
        target_status=STATUS_APPROVED_PENDING_INDEX,
        payload=payload,
    )


@router.post(
    "/{document_id}/reject",
    response_model=ReviewDecisionResponse,
    status_code=status.HTTP_200_OK,
)
async def reject_document(
    document_id: str,
    payload: Optional[ReviewDecisionRequest] = Body(default=None),
    admin_user: AuthUser = Depends(get_admin_user),
    db: Client = Depends(get_db),
) -> ReviewDecisionResponse:
    """Reject a document version in ``pending_review`` or ``review_required``."""
    return _apply_review_decision(
        db=db,
        document_id=document_id,
        reviewer=admin_user,
        decision="rejected",
        target_status=STATUS_REJECTED,
        payload=payload,
    )
