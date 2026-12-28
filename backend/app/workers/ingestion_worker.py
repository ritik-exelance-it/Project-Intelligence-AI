"""Background worker that claims, parses, validates, and retries ingestion jobs.

Job claiming and stale-running recovery delegate to PostgreSQL functions
(``claim_ingestion_job`` with ``FOR UPDATE SKIP LOCKED`` and
``recover_stuck_ingestion_jobs``) defined in Supabase migrations.
"""

from __future__ import annotations

from dataclasses import replace
import signal
import threading
import re
from typing import Any, Callable, Sequence

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.supabase import get_supabase
from app.ingestion.extractors import DocumentParseError
from app.ingestion.isolation import run_isolated
from app.ingestion.pipeline import InspectionResult, inspect_document, summarise

logger = get_logger(__name__)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_STALE_AFTER_SECONDS = 300
DEFAULT_POLL_INTERVAL_SECONDS = 2.0

# Canonical status values allowed by database CHECK constraints.
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_LEASE_LOST = "lease_lost"
DOC_STATUS_VALIDATING = "validating"
ERROR_BACKOFF_SECONDS = 10.0

Inspector = Callable[[str, bytes, tuple[str, ...]], InspectionResult]


class PermanentIngestionError(ValueError):
    """A failure that retrying cannot fix."""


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


def _find_same_content(db: Any, project_id: str, version_id: str, content_hash: str) -> bool:
    """True if another version in the project has identical extracted text."""
    response = (
        db.table("document_versions")
        .select("id")
        .eq("project_id", project_id)
        .eq("extraction_metadata->>content_sha256", content_hash)
        .neq("id", version_id)
        .limit(1)
        .execute()
    )
    return bool(response.data)


def _with_duplicate_check(
    db: Any, project_id: str | None, version_id: str, result: InspectionResult
) -> InspectionResult:
    content_hash = result.extraction_metadata.get("content_sha256")
    if not project_id or not result.extracted_text.strip() or not content_hash:
        return result
    if _find_same_content(db, project_id, version_id, content_hash):
        check = ("duplicate_content", "warning", "medium",
                 "Another document in this project has the same extracted text")
    else:
        check = ("duplicate_content", "passed", "info", "No duplicate content in this project")
    checks = [*result.checks, check]
    overall, risk = summarise(checks)
    return replace(result, checks=checks, overall_status=overall, risk_level=risk)


_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "is",
    "it", "of", "on", "or", "the", "to", "with", "this", "that",
}


def _text_terms(value: Any) -> set[str]:
    if isinstance(value, dict):
        value = " ".join(str(part) for part in value.values())
    if isinstance(value, list):
        value = " ".join(str(part) for part in value)
    if not isinstance(value, str):
        return set()
    return {
        term
        for term in re.findall(r"[A-Za-z0-9][-A-Za-z0-9_]{2,}", value.lower())
        if term not in _STOP_WORDS
    }


def project_relevance_check(
    db: Any, project_id: str | None, document_text: str
) -> tuple[str, str, str] | None:
    """Conservative project relevance signal based on shared descriptive terms."""
    if not project_id or len(document_text.strip()) < 50:
        return None
    projects = (
        db.table("projects")
        .select("name,description,objectives,tech_stack")
        .eq("id", project_id)
        .limit(1)
        .execute()
    ).data or []
    if not projects:
        return None
    project = projects[0]
    project_terms = set()
    for field in ("name", "description", "objectives", "tech_stack"):
        project_terms |= _text_terms(project.get(field))
    document_terms = _text_terms(document_text)
    if len(project_terms) < 3:
        return None

    matched = project_terms & document_terms
    ratio = len(matched) / len(project_terms)
    if ratio == 0:
        return (
            "project_relevance",
            "review_required",
            "high",
            "No meaningful overlap was found between the document and project metadata",
        )
    if ratio < 0.08:
        return (
            "project_relevance",
            "warning",
            "medium",
            f"Low overlap ({ratio:.0%}) with project metadata; human relevance review is recommended",
        )
    return (
        "project_relevance",
        "passed",
        "info",
        f"Document shares terms with project metadata ({ratio:.0%} overlap)",
    )


_CLAIM_RE = re.compile(
    r"(?P<subject>.{0,80}?)(?:\bis\b|\bare\b|\bequals?\b|=)\s*"
    r"(?P<value>-?\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"[.!?\n]", text) if len(part.strip()) >= 8]


def contradiction_check(db: Any, project_id: str | None, version_id: str, text: str) -> tuple[str, str, str, str] | None:
    """Best-effort review signal for direct negation or conflicting numeric claims."""
    if not project_id or len(text.strip()) < 20:
        return None
    versions = (
        db.table("document_versions")
        .select("id,extracted_text")
        .eq("project_id", project_id)
        .neq("id", version_id)
        .limit(100)
        .execute()
    ).data or []

    for sentence in _sentences(text):
        normalized = re.sub(r"[^a-z0-9]+", " ", sentence.lower()).strip()
        words = set(normalized.split())
        without_negation = words - {"not", "never", "no"}
        claim = _CLAIM_RE.search(sentence)
        for other in versions:
            other_text = other.get("extracted_text") or ""
            for other_sentence in _sentences(other_text):
                other_normalized = re.sub(r"[^a-z0-9]+", " ", other_sentence.lower()).strip()
                other_words = set(other_normalized.split())
                other_without_negation = other_words - {"not", "never", "no"}
                if (("not" in words or "never" in words) !=
                        ("not" in other_words or "never" in other_words)):
                    union = without_negation | other_without_negation
                    overlap = len(without_negation & other_without_negation) / max(len(union), 1)
                    if len(union) >= 3 and overlap >= 0.8:
                        return (
                            "contradiction",
                            "warning",
                            "medium",
                            "Potential contradiction: one statement is negated by another document",
                        )

                if claim:
                    other_claim = _CLAIM_RE.search(other_sentence)
                    if not other_claim:
                        continue
                    subject = re.sub(r"[^a-z0-9]+", " ", claim.group("subject").lower()).strip()
                    other_subject = re.sub(
                        r"[^a-z0-9]+", " ", other_claim.group("subject").lower()
                    ).strip()
                    subject_terms = set(subject.split())
                    other_subject_terms = set(other_subject.split())
                    union = subject_terms | other_subject_terms
                    overlap = len(subject_terms & other_subject_terms) / max(len(union), 1)
                    if subject_terms and other_subject_terms and overlap >= 0.6 and (
                        claim.group("value") != other_claim.group("value")
                    ):
                        return (
                            "contradiction",
                            "warning",
                            "medium",
                            "Potential numeric contradiction between project documents",
                        )
    return (
        "contradiction",
        "passed",
        "info",
        "No likely direct contradiction was detected",
    )


def _with_context_checks(
    db: Any,
    project_id: str | None,
    version_id: str,
    result: InspectionResult,
) -> InspectionResult:
    checks = list(result.checks)
    relevance = project_relevance_check(db, project_id, result.extracted_text)
    if relevance:
        checks.append(relevance)
    contradiction = contradiction_check(db, project_id, version_id, result.extracted_text)
    if contradiction:
        checks.append(contradiction)
    if len(checks) == len(result.checks):
        return result
    overall, risk = summarise(checks)
    return replace(result, checks=checks, overall_status=overall, risk_level=risk)


def process_claimed_job(
    db: Any,
    job: dict[str, Any],
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    inspector: Inspector = inspect_document,
) -> dict[str, Any]:
    """Download and inspect a claimed job, then finalize it in one database transaction.

    Both finalizing functions return nothing when the job's lease was lost (it timed
    out and was recovered), in which case this attempt's results are discarded.
    """
    job_id = str(job["id"])
    version_id = str(job["document_version_id"])
    attempts = int(job.get("attempts") or 1)

    try:
        versions = (
            db.table("document_versions")
            .select("id,document_id,project_id,original_filename,storage_path")
            .eq("id", version_id)
            .limit(1)
            .execute()
        ).data or []
        if not versions:
            raise PermanentIngestionError(f"Document version '{version_id}' not found")
        version = versions[0]
        document_id = str(version["document_id"])

        documents = (
            db.table("documents")
            .select("title,description")
            .eq("id", document_id)
            .limit(1)
            .execute()
        ).data or [{}]

        db.table("document_versions").update({"status": DOC_STATUS_VALIDATING}).eq(
            "id", version_id
        ).execute()
        db.table("documents").update({"status": DOC_STATUS_VALIDATING}).eq(
            "id", document_id
        ).eq("current_version_id", version_id).execute()

        file_content = db.storage.from_("documents").download(str(version["storage_path"]))
        if not isinstance(file_content, (bytes, bytearray)):
            raise ValueError("Downloaded document payload is not bytes")

        result = inspector(
            str(version["original_filename"]),
            bytes(file_content),
            (documents[0].get("title") or "", documents[0].get("description") or ""),
        )
        result = _with_duplicate_check(db, version.get("project_id"), version_id, result)
        result = _with_context_checks(
            db, version.get("project_id"), version_id, result
        )

        final_status = db.rpc(
            "complete_ingestion_job",
            {
                "p_job_id": job_id,
                "p_attempt": attempts,
                "p_extracted_text": result.extracted_text,
                "p_extraction_metadata": result.extraction_metadata,
                "p_overall_status": result.overall_status,
                "p_risk_level": result.risk_level,
                "p_summary": "Document parsing and trust validation findings",
                "p_checks": [
                    dict(zip(("check_name", "status", "severity", "details"), check))
                    for check in result.checks
                ],
            },
        ).execute().data

        if not final_status:
            logger.warning("ingestion_job_lease_lost", job_id=job_id, attempts=attempts)
            return {**job, "status": JOB_STATUS_LEASE_LOST}
        logger.info(
            "ingestion_job_completed",
            job_id=job_id,
            document_id=document_id,
            version_id=version_id,
            status=final_status,
            attempts=attempts,
        )
        return {**job, "status": JOB_STATUS_COMPLETED, "document_status": final_status}

    except Exception as exc:
        permanent = isinstance(exc, (DocumentParseError, PermanentIngestionError))
        # Parser messages are written for users; other exceptions may hold internals.
        error_message = str(exc)[:1000] if permanent else (
            f"Temporary processing error ({type(exc).__name__})"
        )
        outcome = db.rpc(
            "fail_ingestion_job",
            {
                "p_job_id": job_id,
                "p_attempt": attempts,
                "p_error": error_message,
                "p_max_attempts": max_attempts,
                "p_permanent": permanent,
            },
        ).execute().data
        logger.warning(
            "ingestion_job_attempt_failed",
            job_id=job_id,
            version_id=version_id,
            attempts=attempts,
            outcome=outcome,
            error=str(exc)[:1000],
        )
        return {**job, "status": outcome or JOB_STATUS_LEASE_LOST, "error_message": error_message}


def run_once(
    db: Any,
    *,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    stale_after_seconds: int = DEFAULT_STALE_AFTER_SECONDS,
    job_types: Sequence[str] | None = None,
    inspector: Inspector = inspect_document,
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
    return process_claimed_job(db, job, max_attempts=max_attempts, inspector=inspector)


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
        inspector: Inspector = inspect_document,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if stale_after_seconds < 1:
            raise ValueError("stale_after_seconds must be at least 1")
        if poll_interval_seconds < 0:
            raise ValueError("poll_interval_seconds must be non-negative")

        self.db = db
        self.inspector = inspector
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
            inspector=self.inspector,
        )

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        stop = stop_event or threading.Event()
        while not stop.is_set():
            try:
                result = self.run_once()
            except Exception as exc:  # a database outage must not kill the worker
                logger.error("ingestion_worker_poll_failed", error=str(exc))
                stop.wait(max(self.poll_interval_seconds, ERROR_BACKOFF_SECONDS))
                continue
            if result is None:
                stop.wait(self.poll_interval_seconds)


def main() -> None:
    """Run the worker process: ``python -m app.workers.ingestion_worker``."""
    configure_logging()

    def isolated_inspector(
        filename: str, content: bytes, extra_texts: tuple[str, ...]
    ) -> InspectionResult:
        return run_isolated(
            inspect_document,
            (filename, content, extra_texts, settings.MAX_EXTRACTED_TEXT_CHARS),
            timeout_seconds=settings.INGESTION_PARSE_TIMEOUT_SECONDS,
            memory_limit_mb=settings.INGESTION_PARSE_MEMORY_MB,
        )

    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    logger.info("ingestion_worker_started")
    IngestionWorker(
        get_supabase(),
        # The lease must outlive the parse timeout, or healthy jobs get re-claimed.
        stale_after_seconds=max(
            DEFAULT_STALE_AFTER_SECONDS, settings.INGESTION_PARSE_TIMEOUT_SECONDS * 2
        ),
        job_types=("parse_and_validate",),
        inspector=isolated_inspector,
    ).run_forever(stop)
    logger.info("ingestion_worker_stopped")


if __name__ == "__main__":
    main()
