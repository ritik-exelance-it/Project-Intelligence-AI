"""Background worker for embedding approved documents."""
import asyncio
import signal
import sys
import uuid
from datetime import datetime, timezone

from app.core.supabase import get_supabase
from app.core.logging import configure_logging, get_logger
from app.services.embedding_service import EmbeddingService

configure_logging()
logger = get_logger(__name__)

# Graceful shutdown flag
shutdown_requested = False


def signal_handler(signum, frame):
    """Handle shutdown signals."""
    global shutdown_requested
    logger.info("shutdown_signal_received", signal=signum)
    shutdown_requested = True


async def claim_embedding_job(db, worker_id: str) -> str | None:
    """
    Claim a pending embedding job.
    
    Args:
        db: Supabase client
        worker_id: Unique worker ID
        
    Returns:
        Job ID if claimed, None if no jobs available
    """
    try:
        # Use FOR UPDATE SKIP LOCKED pattern via RPC
        result = db.rpc(
            "claim_ingestion_job",
            {
                "p_job_type": "embed",
                "p_worker_id": worker_id,
            }
        ).execute()
        
        if result.data and len(result.data) > 0:
            job_id = result.data[0]
            logger.info(
                "job_claimed",
                job_id=job_id,
                worker_id=worker_id,
                job_type="embed",
            )
            return job_id
        
        return None
    except Exception as e:
        logger.error("claim_job_error", error=str(e), worker_id=worker_id)
        return None


async def run_worker():
    """Main worker loop."""
    worker_id = f"embedding-worker-{uuid.uuid4().hex[:8]}"
    
    logger.info(
        "embedding_worker_started",
        worker_id=worker_id,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    
    # Register signal handlers
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    
    db = get_supabase()
    
    while not shutdown_requested:
        try:
            # Try to claim a job
            job_id = await claim_embedding_job(db, worker_id)
            
            if job_id:
                # Process the job
                async with EmbeddingService(db, worker_id) as service:
                    try:
                        await service.process_embedding_job(job_id)
                    except Exception as e:
                        logger.error(
                            "job_processing_error",
                            job_id=job_id,
                            worker_id=worker_id,
                            error=str(e),
                        )
                        # Job status is already updated by service
                        # Continue to next job
            else:
                # No jobs available, sleep
                await asyncio.sleep(5)
        
        except Exception as e:
            logger.error(
                "worker_loop_error",
                worker_id=worker_id,
                error=str(e),
            )
            # Sleep before retrying
            await asyncio.sleep(10)
    
    logger.info(
        "embedding_worker_stopped",
        worker_id=worker_id,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


def main():
    """Entry point for the embedding worker."""
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logger.info("worker_interrupted")
        sys.exit(0)
    except Exception as e:
        logger.error("worker_fatal_error", error=str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()
