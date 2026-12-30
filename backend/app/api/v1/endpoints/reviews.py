"""Document inspection, review (approve/reject) and retry endpoints."""

from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from supabase import Client

from app.api.deps import get_admin_user, get_db, get_user
from app.core.logging import get_logger
from app.core.security import AuthUser

logger = get_logger(__name__)

router = APIRouter()

_OUTCOME_STATUS = {
    "not_found": status.HTTP_404_NOT_FOUND,
    "conflict": status.HTTP_409_CONFLICT,
    "notes_required": status.HTTP_422_UNPROCESSABLE_CONTENT,
}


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


def _call(db: Client, function: str, params: dict) -> dict:
    """Run a transactional database function and translate its outcome to HTTP."""
    result = db.rpc(function, params).execute().data
    if not isinstance(result, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The operation could not be completed",
        )
    if result.get("outcome") != "ok":
        raise HTTPException(
            status_code=_OUTCOME_STATUS.get(result.get("outcome"), status.HTTP_409_CONFLICT),
            detail=result.get("message"),
        )
    return result


def _apply_review_decision(
    db: Client,
    document_id: UUID,
    reviewer: AuthUser,
    decision: Literal["approved", "rejected"],
    payload: Optional[ReviewDecisionRequest],
) -> ReviewDecisionResponse:
    notes = payload.notes if payload else None
    result = _call(db, "review_document_version", {
        "p_document_id": str(document_id),
        "p_version_id": str(payload.version_id) if payload and payload.version_id else None,
        "p_reviewer_id": reviewer.user_id,
        "p_decision": decision,
        "p_notes": notes,
    })
    logger.info(
        "document_reviewed",
        document_id=str(document_id),
        document_version_id=result["document_version_id"],
        reviewer_id=reviewer.user_id,
        decision=decision,
    )
    return ReviewDecisionResponse(
        document_id=str(document_id),
        document_version_id=result["document_version_id"],
        approval_id=result["approval_id"],
        reviewer_id=reviewer.user_id,
        decision=decision,
        status=result["status"],
        reviewer_notes=notes,
    )


@router.post("/{document_id}/approve", response_model=ReviewDecisionResponse)
def approve_document(
    document_id: UUID,
    payload: Optional[ReviewDecisionRequest] = Body(default=None),
    admin_user: AuthUser = Depends(get_admin_user),
    db: Client = Depends(get_db),
) -> ReviewDecisionResponse:
    """Approve the current version when ``pending_review`` or ``review_required``."""
    return _apply_review_decision(db, document_id, admin_user, "approved", payload)


@router.post("/{document_id}/reject", response_model=ReviewDecisionResponse)
def reject_document(
    document_id: UUID,
    payload: Optional[ReviewDecisionRequest] = Body(default=None),
    admin_user: AuthUser = Depends(get_admin_user),
    db: Client = Depends(get_db),
) -> ReviewDecisionResponse:
    """Reject the current version when ``pending_review`` or ``review_required``."""
    return _apply_review_decision(db, document_id, admin_user, "rejected", payload)


def _get_document_row(db: Client, document_id: UUID) -> dict:
    rows = (
        db.table("documents")
        .select("id,current_version_id,status,uploaded_by")
        .eq("id", str(document_id))
        .limit(1)
        .execute()
    ).data or []
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return rows[0]


@router.get("/{document_id}/preview")
def preview_document(
    document_id: UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(20_000, ge=1, le=100_000),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    """Page through the extracted content of the current version."""
    document = _get_document_row(db, document_id)
    rows = []
    if document.get("current_version_id"):
        rows = (
            db.table("document_versions")
            .select("id,original_filename,status,extracted_text,extraction_metadata")
            .eq("id", document["current_version_id"])
            .limit(1)
            .execute()
        ).data or []
    version = rows[0] if rows else {}
    text = version.get("extracted_text") or ""
    return {
        "document_id": str(document_id),
        "document_version_id": version.get("id"),
        "status": document.get("status"),
        "filename": version.get("original_filename"),
        "metadata": version.get("extraction_metadata") or {},
        "text": text[offset:offset + limit],
        "offset": offset,
        "total_chars": len(text),
    }


@router.get("/{document_id}/validation")
def get_validation_report(
    document_id: UUID,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    """Latest validation report and checks for the current version, plus job state."""
    document = _get_document_row(db, document_id)
    version_id = document.get("current_version_id")
    report = None
    checks: list = []
    job = None
    if version_id:
        reports = (
            db.table("validation_reports")
            .select("id,overall_status,risk_level,summary,created_at")
            .eq("document_version_id", version_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        ).data or []
        if reports:
            report = reports[0]
            checks = (
                db.table("validation_checks")
                .select("check_name,status,severity,details")
                .eq("report_id", report["id"])
                .execute()
            ).data or []
        jobs = (
            db.table("ingestion_jobs")
            .select("status,attempts,error_message,created_at,completed_at")
            .eq("document_version_id", version_id)
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        ).data or []
        job = jobs[0] if jobs else None
    return {
        "document_id": str(document_id),
        "document_version_id": version_id,
        "status": document.get("status"),
        "report": report,
        "checks": checks,
        "job": job,
    }


@router.post("/{document_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_document(
    document_id: UUID,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> dict:
    """Queue failed processing again (uploader or admin)."""
    document = _get_document_row(db, document_id)
    if current_user.role != "admin" and document.get("uploaded_by") != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the uploader or an admin can retry processing",
        )
    result = _call(db, "retry_document_ingestion", {"p_document_id": str(document_id)})
    return {"document_id": str(document_id), "job_id": result["job_id"], "status": result.get("status", "uploaded")}
