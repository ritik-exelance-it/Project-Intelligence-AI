"""Background worker that claims, parses, validates, and retries ingestion jobs.

Job claiming and stale-running recovery delegate to PostgreSQL functions
(``claim_ingestion_job`` with ``FOR UPDATE SKIP LOCKED`` and
``recover_stuck_ingestion_jobs``) defined in Supabase migrations.
"""

from __future__ import annotations

from datetime import datetime, timezone
import threading
import time
from typing import Any, Sequence

from app.core.logging import get_logger
from app.ingestion.parser import parse_document
from app.ingestion.trust_checker import extract_document_text_for_trust, scan_trust

logger = get_logger(__name__)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_STALE_AFTER_SECONDS = 300
DEFAULT_POLL_INTERVAL_SECONDS = 2.0

# Canonical status values allowed by database CHECK constraints.
JOB_STATUS_PENDING = "pending"
JOB_STATUS_RUNNING = "running"
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_FAILED = "failed"

DOC_STATUS_VALIDATING = "validating"
DOC_STATUS_PENDING_REVIEW = "pending_review"
DOC_STATUS_REVIEW_REQUIRED = "review_required"
DOC_STATUS_FAILED = "failed"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def claim_next_job(
    db: Any,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    job_types: Sequence[str] | None = None,
) -> dict[str, Any] | None:
    """Atomically claim one pending job using ``FOR UPDATE SKIP LOCKED``."""
    params: dict[str, Any] = {
        "p_max_attempts": max_attempts,
        "p_job_types": list(job_types) if job_types is not None else None,
    }
    response = db.rpc("claim_ingestion_job", params).execute()
    rows = response.data or []
    if not rows:
        return None
    if isinstance(rows, dict):
        return rows
    return rows[0]


def recover_stuck_jobs(
    db: Any,
    *,
    stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> list[dict[str, Any]]:
    """Recover jobs stuck in ``running`` past ``stale_after_seconds``."""
    response = db.rpc(
        "recover_stuck_ingestion_jobs",
        {
            "p_stale_after_seconds": stale_after_seconds,
            "p_max_attempts": max_attempts,
        },
    ).execute()
    rows = response.data or []
    if isinstance(rows, dict):
        return [rows]
    return list(rows)


def _persist_validation_report(
    db: Any,
    document_version_id: str,
    checks: Sequence[tuple[str, str, str, str]],
) -> str:
    requires_review = any(check[1] == "review_required" for check in checks)
    overall_status = "review_required" if requires_review else "passed"
    risk_level = "high" if requires_review else "low"

    report_result = (
        db.table("validation_reports")
        .insert(
            {
                "document_version_id": document_version_id,
                "overall_status": overall_status,
                "risk_level": risk_level,
                "summary": "Document parsing and trust validation findings",
            }
        )
        .execute()
    )
    if not report_result.data:
        raise RuntimeError("Failed to create validation report")

    report_id = report_result.data[0]["id"]
    check_rows = [
        {
            "report_id": report_id,
            "check_name": check_name,
            "status": check_status,
            "severity": severity,
            "details": details,
        }
        for check_name, check_status, severity, details in checks
    ]
    if check_rows:
        db.table("validation_checks").insert(check_rows).execute()

    return DOC_STATUS_REVIEW_REQUIRED if requires_review else DOC_STATUS_PENDING_REVIEW


def process_claimed_job(
    db: Any,
    job: dict[str, Any],
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> dict[str, Any]:
    """Download, parse, trust-scan, and finalize a claimed ``ingestion_jobs`` row."""
    job_id = str(job["id"])
    version_id = str(job["document_version_id"])
    attempts = int(job.get("attempts") or 1)
    document_id: str | None = None

    try:
        version_resp = (
            db.table("document_versions")
            .select("id,document_id,original_filename,storage_path")
            .eq("id", version_id)
            .limit(1)
            .execute()
        )
        versions = version_resp.data or []
        if not versions:
            raise ValueError(f"Document version '{version_id}' not found")

        version = versions[0]
        document_id = str(version["document_id"])
        original_filename = str(version["original_filename"])
        storage_path = str(version["storage_path"])

        db.table("document_versions").update({"status": DOC_STATUS_VALIDATING}).eq(
            "id", version_id
        ).execute()
        db.table("documents").update({"status": DOC_STATUS_VALIDATING}).eq(
            "id", document_id
        ).execute()

        file_content = db.storage.from_("documents").download(storage_path)
        if not isinstance(file_content, (bytes, bytearray)):
            raise ValueError("Downloaded document payload is not bytes")
        raw_bytes = bytes(file_content)

        parsed = parse_document(original_filename, raw_bytes)
        extraction_metadata: dict[str, Any] = {
            **parsed.metadata,
            "source_format": parsed.source_format,
            "block_count": len(parsed.blocks),
        }
        if parsed.page_count is not None:
            extraction_metadata["page_count"] = parsed.page_count

        db.table("document_versions").update(
            {
                "extracted_text": parsed.extracted_text,
                "extraction_metadata": extraction_metadata,
            }
        ).eq("id", version_id).execute()

        trust_extract = extract_document_text_for_trust(original_filename, raw_bytes)
        trust_checks = scan_trust(
            trust_extract.text,
            metadata_texts=[original_filename],
            parse_failed=trust_extract.parse_failed,
            truncated=trust_extract.truncated,
            parse_error=trust_extract.error,
        )
        next_doc_status = _persist_validation_report(db, version_id, trust_checks)

        db.table("document_versions").update({"status": next_doc_status}).eq(
            "id", version_id
        ).execute()
        db.table("documents").update({"status": next_doc_status}).eq(
            "id", document_id
        ).execute()

        completed_at = _utc_now_iso()
        job_update = {
            "status": JOB_STATUS_COMPLETED,
            "completed_at": completed_at,
            "error_message": None,
        }
        db.table("ingestion_jobs").update(job_update).eq("id", job_id).execute()

        logger.info(
            "ingestion_job_completed",
            job_id=job_id,
            document_id=document_id,
            version_id=version_id,
            status=next_doc_status,
            attempts=attempts,
        )
        return {**job, **job_update, "document_status": next_doc_status}

    except Exception as exc:
        error_message = str(exc)[:1000]
        exhausted = attempts >= max_attempts
        if exhausted:
            job_update = {
                "status": JOB_STATUS_FAILED,
                "completed_at": _utc_now_iso(),
                "error_message": error_message,
            }
            db.table("ingestion_jobs").update(job_update).eq("id", job_id).execute()
            db.table("document_versions").update({"status": DOC_STATUS_FAILED}).eq(
                "id", version_id
            ).execute()
            if document_id is not None:
                db.table("documents").update({"status": DOC_STATUS_FAILED}).eq(
                    "id", document_id
                ).execute()
            logger.error(
                "ingestion_job_failed",
                job_id=job_id,
                version_id=version_id,
                attempts=attempts,
                error=error_message,
            )
        else:
            job_update = {
                "status": JOB_STATUS_PENDING,
                "started_at": None,
                "error_message": error_message,
            }
            db.table("ingestion_jobs").update(job_update).eq("id", job_id).execute()
            logger.warning(
                "ingestion_job_retry_scheduled",
                job_id=job_id,
                version_id=version_id,
                attempts=attempts,
                max_attempts=max_attempts,
                error=error_message,
            )
        return {**job, **job_update}


def run_once(
    db: Any,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
    job_types: Sequence[str] | None = None,
) -> dict[str, Any] | None:
    """Recover stale running jobs, claim the next pending job, and process it."""
    recovered = recover_stuck_jobs(
        db,
        stale_after_seconds=stale_after_seconds,
        max_attempts=max_attempts,
    )
    if recovered:
        logger.warning("stale_ingestion_jobs_recovered", count=len(recovered))

    job = claim_next_job(db, max_attempts=max_attempts, job_types=job_types)
    if job is None:
        return None
    return process_claimed_job(db, job, max_attempts=max_attempts)


class IngestionWorker:
    """Polling worker loop backed by ``claim_ingestion_job``."""

    def __init__(
        self,
        db: Any,
        *,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        job_types: Sequence[str] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if stale_after_seconds < 1:
            raise ValueError("stale_after_seconds must be at least 1")
        if poll_interval_seconds < 0:
            raise ValueError("poll_interval_seconds must be non-negative")

        self.db = db
        self.max_attempts = max_attempts
        self.stale_after_seconds = stale_after_seconds
        self.poll_interval_seconds = poll_interval_seconds
        self.job_types = tuple(job_types) if job_types is not None else None

    def run_once(self) -> dict[str, Any] | None:
        return run_once(
            self.db,
            max_attempts=self.max_attempts,
            stale_after_seconds=self.stale_after_seconds,
            job_types=self.job_types,
        )

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        while stop_event is None or not stop_event.is_set():
            result = self.run_once()
            if result is None:
                if stop_event is not None:
                    stop_event.wait(self.poll_interval_seconds)
                else:
                    time.sleep(self.poll_interval_seconds)
