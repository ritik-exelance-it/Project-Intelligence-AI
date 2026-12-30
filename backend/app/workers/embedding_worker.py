"""Worker that chunks and embeds approved document versions.

Run with ``python -m app.workers.embedding_worker``. Claiming, retries and stale
recovery use the same database functions as the ingestion worker.
"""
from __future__ import annotations

from datetime import datetime, timezone
import signal
import threading
from typing import Any, Callable

from app.ai.embeddings import EmbeddingError, InvalidEmbeddingError, OllamaEmbeddings
from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.supabase import get_supabase
from app.ingestion.chunker import chunk_blocks, embedding_text
from app.ingestion.extractors import DocumentParseError, ParsedDocument
from app.ingestion.isolation import run_isolated
from app.ingestion.parser import parse_document
from app.ingestion.pipeline import _clean
from app.workers.ingestion_worker import (
    DEFAULT_MAX_ATTEMPTS,
    DEFAULT_STALE_AFTER_SECONDS,
    PermanentIngestionError,
    claim_next_job,
    recover_stuck_jobs,
)

logger = get_logger(__name__)

BATCH_SIZE = 16
POLL_SECONDS = 5.0
RETRY_DELAY_SECONDS = 30.0  # give a restarting Ollama time before the next attempt

Parser = Callable[[str, bytes], ParsedDocument]


class LeaseLost(Exception):
    """The job timed out and was recovered; this attempt must stop."""


def isolated_parser(filename: str, content: bytes) -> ParsedDocument:
    return run_isolated(
        parse_document,
        (filename, content),
        timeout_seconds=settings.INGESTION_PARSE_TIMEOUT_SECONDS,
        memory_limit_mb=settings.INGESTION_PARSE_MEMORY_MB,
    )


def _heartbeat(db: Any, job_id: str, attempt: int) -> None:
    rows = (
        db.table("ingestion_jobs")
        .update({"started_at": datetime.now(timezone.utc).isoformat()})
        .eq("id", job_id)
        .eq("status", "running")
        .eq("attempts", attempt)
        .execute()
    ).data
    if not rows:
        raise LeaseLost()


def process_job(
    db: Any,
    job: dict[str, Any],
    embedder: OllamaEmbeddings,
    *,
    parser: Parser = isolated_parser,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
) -> str | None:
    """Return ``indexed``, ``superseded``, ``pending``, ``failed`` or None (lease lost)."""
    job_id = str(job["id"])
    attempt = int(job["attempts"])
    version_id = str(job["document_version_id"])

    try:
        versions = (
            db.table("document_versions")
            .select("original_filename,storage_path")
            .eq("id", version_id)
            .limit(1)
            .execute()
        ).data
        if not versions:
            raise PermanentIngestionError("Document version not found")
        content = db.storage.from_("documents").download(versions[0]["storage_path"])

        _heartbeat(db, job_id, attempt)
        chunks = chunk_blocks(parser(versions[0]["original_filename"], content).blocks)
        if not chunks:
            raise PermanentIngestionError("No text could be extracted to index")

        vectors: list[list[float]] = []
        for start in range(0, len(chunks), BATCH_SIZE):
            _heartbeat(db, job_id, attempt)
            batch = chunks[start:start + BATCH_SIZE]
            vectors += embedder.embed_batch([_clean(embedding_text(c)) for c in batch])

        _heartbeat(db, job_id, attempt)
        outcome = db.rpc(
            "complete_embed_job",
            {
                "p_job_id": job_id,
                "p_attempt": attempt,
                "p_chunks": [
                    {
                        "chunk_index": chunk.chunk_index,
                        "content": _clean(chunk.content),
                        "heading_path": _clean(chunk.heading_path),
                        "page_number": chunk.page_number,
                        "metadata": _clean(chunk.metadata),
                        "embedding": vector,
                    }
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            },
        ).execute().data
        logger.info("embed_job_finished", job_id=job_id, outcome=outcome, chunks=len(chunks))
        return outcome

    except LeaseLost:
        logger.warning("embed_job_lease_lost", job_id=job_id, attempts=attempt)
        return None
    except Exception as exc:
        permanent = isinstance(
            exc, (DocumentParseError, PermanentIngestionError, InvalidEmbeddingError)
        )
        # Shown to users, so keep server addresses and internals out of it.
        if permanent:
            message = str(exc)[:1000]
        elif isinstance(exc, EmbeddingError):
            message = "Could not get embeddings from the embedding server"
        else:
            message = f"Temporary processing error ({type(exc).__name__})"
        outcome = db.rpc(
            "fail_ingestion_job",
            {
                "p_job_id": job_id,
                "p_attempt": attempt,
                "p_error": message,
                "p_max_attempts": max_attempts,
                "p_permanent": permanent,
            },
        ).execute().data
        logger.warning(
            "embed_job_attempt_failed",
            job_id=job_id,
            attempts=attempt,
            outcome=outcome,
            error=str(exc)[:1000],
        )
        return outcome


def run_once(db: Any, embedder: OllamaEmbeddings, *, parser: Parser = isolated_parser) -> tuple[bool, str | None]:
    """Process at most one job. Returns ``(claimed, outcome)``."""
    recover_stuck_jobs(
        db,
        stale_after_seconds=max(
            DEFAULT_STALE_AFTER_SECONDS, settings.INGESTION_PARSE_TIMEOUT_SECONDS * 2
        ),
    )
    job = claim_next_job(db, job_types=("embed",))
    if job is None:
        return False, None
    return True, process_job(db, job, embedder, parser=parser)


def main() -> None:
    configure_logging()
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())

    db = get_supabase()
    embedder = OllamaEmbeddings()
    logger.info("embedding_worker_started", model=embedder.model)
    try:
        while not stop.is_set():
            try:
                claimed, outcome = run_once(db, embedder)
            except Exception as exc:  # a database outage must not kill the worker
                logger.error("embedding_worker_poll_failed", error=str(exc))
                stop.wait(RETRY_DELAY_SECONDS)
                continue
            if outcome == "pending":
                stop.wait(RETRY_DELAY_SECONDS)
            elif not claimed:
                stop.wait(POLL_SECONDS)
    finally:
        embedder.close()
    logger.info("embedding_worker_stopped")


if __name__ == "__main__":
    main()
