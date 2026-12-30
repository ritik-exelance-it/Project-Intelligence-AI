"""Embedding service for processing approved documents."""
from __future__ import annotations

import asyncio
from typing import Any, List, Tuple
from datetime import datetime, timezone

from app.ai.embeddings import OllamaEmbeddings, InvalidEmbeddingError, OllamaConnectionError
from app.ingestion.parser import parse_document
from app.ingestion.chunker import chunk_blocks, embedding_text, Chunk
from app.ingestion.isolation import run_isolated
from app.core.logging import get_logger
from app.core.config import settings

logger = get_logger(__name__)


class EmbeddingService:
    """Service for embedding approved documents."""
    
    def __init__(self, db: Any, worker_id: str):
        self.db = db
        self.worker_id = worker_id
        self.embeddings = OllamaEmbeddings()
    
    async def close(self):
        """Close resources."""
        await self.embeddings.close()
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()
    
    async def process_embedding_job(self, job_id: str):
        """
        Process a single embedding job.
        
        Args:
            job_id: ID of the ingestion_job to process
            
        Raises:
            Exception: If processing fails
        """
        logger.info("embedding_job_started", job_id=job_id, worker_id=self.worker_id)
        
        # Get job details
        job = await self._get_job(job_id)
        if not job:
            logger.warning("embedding_job_not_found", job_id=job_id)
            return
        
        document_version_id = job["document_version_id"]
        
        try:
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Fetch document version and file
            version_data = await self._get_document_version(document_version_id)
            if not version_data:
                raise Exception(f"Document version {document_version_id} not found")
            
            document_id = version_data["document_id"]
            project_id = await self._get_project_id(document_id)
            
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Fetch file from storage
            file_content = await self._fetch_file_from_storage(
                version_data["storage_path"]
            )
            
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Parse document with isolation
            logger.info(
                "parsing_document",
                document_version_id=document_version_id,
                filename=version_data["original_filename"],
            )
            
            parsed_doc = await self._parse_document_isolated(
                version_data["original_filename"],
                file_content,
            )
            
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Chunk document
            logger.info(
                "chunking_document",
                document_version_id=document_version_id,
                block_count=len(parsed_doc.blocks),
            )
            
            chunks = chunk_blocks(parsed_doc.blocks)
            
            if not chunks:
                logger.warning(
                    "no_chunks_generated",
                    document_version_id=document_version_id,
                )
                # Mark as indexed even with no chunks
                await self._mark_indexed(
                    job_id,
                    document_version_id,
                    document_id,
                    [],
                    project_id,
                )
                return
            
            logger.info(
                "chunks_generated",
                document_version_id=document_version_id,
                chunk_count=len(chunks),
            )
            
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Generate embeddings
            logger.info(
                "generating_embeddings",
                document_version_id=document_version_id,
                chunk_count=len(chunks),
            )
            
            chunk_data = await self._generate_embeddings_for_chunks(
                chunks,
                job_id,
            )
            
            # Update heartbeat
            await self._update_heartbeat(job_id)
            
            # Save chunks and mark as indexed (atomic)
            logger.info(
                "saving_chunks",
                document_version_id=document_version_id,
                chunk_count=len(chunk_data),
            )
            
            await self._mark_indexed(
                job_id,
                document_version_id,
                document_id,
                chunk_data,
                project_id,
            )
            
            logger.info(
                "embedding_job_completed",
                job_id=job_id,
                document_version_id=document_version_id,
                chunk_count=len(chunk_data),
            )
            
        except (OllamaConnectionError, InvalidEmbeddingError) as e:
            # Retriable or validation errors
            logger.error(
                "embedding_job_failed",
                job_id=job_id,
                document_version_id=document_version_id,
                error=str(e),
                error_type=type(e).__name__,
            )
            await self._mark_failed(
                job_id,
                document_version_id,
                str(e),
            )
            raise
        except Exception as e:
            logger.error(
                "embedding_job_error",
                job_id=job_id,
                document_version_id=document_version_id,
                error=str(e),
            )
            await self._mark_failed(
                job_id,
                document_version_id,
                str(e),
            )
            raise
    
    async def _parse_document_isolated(
        self,
        filename: str,
        file_content: bytes,
    ) -> Any:
        """Parse document in isolated process."""
        loop = asyncio.get_event_loop()
        
        def _parse():
            return parse_document(filename, file_content)
        
        # Run in executor to avoid blocking
        parsed_doc = await loop.run_in_executor(
            None,
            run_isolated,
            _parse,
            (),
            settings.INGESTION_PARSE_TIMEOUT_SECONDS,
            settings.INGESTION_PARSE_MEMORY_MB,
        )
        
        return parsed_doc
    
    async def _generate_embeddings_for_chunks(
        self,
        chunks: List[Chunk],
        job_id: str,
    ) -> List[Tuple[Chunk, List[float]]]:
        """
        Generate embeddings for all chunks with periodic heartbeats.
        
        Args:
            chunks: List of chunks to embed
            job_id: Job ID for heartbeat updates
            
        Returns:
            List of (chunk, embedding) tuples
        """
        chunk_data: List[Tuple[Chunk, List[float]]] = []
        
        # Process in batches of 10
        batch_size = 10
        for i in range(0, len(chunks), batch_size):
            batch_chunks = chunks[i:i + batch_size]
            
            # Prepare embedding texts
            texts = [embedding_text(chunk) for chunk in batch_chunks]
            
            # Generate embeddings
            embeddings = await self.embeddings.embed_batch(texts)
            
            # Pair chunks with embeddings
            for chunk, emb in zip(batch_chunks, embeddings):
                chunk_data.append((chunk, emb))
            
            # Update heartbeat after each batch
            await self._update_heartbeat(job_id)
            
            logger.debug(
                "batch_embedded",
                job_id=job_id,
                batch_number=i // batch_size + 1,
                batch_size=len(batch_chunks),
            )
        
        return chunk_data
    
    async def _get_job(self, job_id: str) -> dict | None:
        """Fetch job details."""
        result = self.db.table("ingestion_jobs").select("*").eq("id", job_id).execute()
        if result.data and len(result.data) > 0:
            return result.data[0]
        return None
    
    async def _get_document_version(self, version_id: str) -> dict | None:
        """Fetch document version details."""
        result = (
            self.db.table("document_versions")
            .select("*")
            .eq("id", version_id)
            .execute()
        )
        if result.data and len(result.data) > 0:
            return result.data[0]
        return None
    
    async def _get_project_id(self, document_id: str) -> str:
        """Get project_id for a document."""
        result = (
            self.db.table("documents")
            .select("project_id")
            .eq("id", document_id)
            .execute()
        )
        if result.data and len(result.data) > 0:
            return result.data[0]["project_id"]
        raise Exception(f"Document {document_id} not found")
    
    async def _fetch_file_from_storage(self, storage_path: str) -> bytes:
        """Fetch file from Supabase Storage."""
        try:
            response = self.db.storage.from_("documents").download(storage_path)
            return response
        except Exception as e:
            logger.error("storage_fetch_failed", storage_path=storage_path, error=str(e))
            raise Exception(f"Failed to fetch file from storage: {e}") from e
    
    async def _update_heartbeat(self, job_id: str):
        """Update job started_at to prevent stuck-job recovery."""
        now = datetime.now(timezone.utc).isoformat()
        self.db.table("ingestion_jobs").update({"started_at": now}).eq("id", job_id).execute()
    
    async def _mark_indexed(
        self,
        job_id: str,
        document_version_id: str,
        document_id: str,
        chunk_data: List[Tuple[Chunk, List[float]]],
        project_id: str,
    ):
        """
        Atomically replace chunks and mark document as indexed.
        
        Uses database function that:
        1. Verifies job is still running and owned by this worker
        2. Verifies version is still current and approved
        3. Deletes old chunks for this version
        4. Inserts new chunks
        5. Updates document and version status to 'indexed'
        6. Marks job as completed
        """
        # Prepare chunk records
        chunk_records = []
        for chunk, embedding in chunk_data:
            chunk_records.append({
                "document_version_id": document_version_id,
                "project_id": project_id,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "heading_path": chunk.heading_path or "",
                "page_number": chunk.page_number,
                "metadata": chunk.metadata,
                "embedding": embedding,  # Will be converted to pgvector
            })
        
        # Call database function
        try:
            result = self.db.rpc(
                "replace_chunks_and_mark_indexed",
                {
                    "p_job_id": job_id,
                    "p_document_version_id": document_version_id,
                    "p_document_id": document_id,
                    "p_chunks": chunk_records,
                }
            ).execute()
            
            if not result.data or not result.data[0]:
                raise Exception("Function returned false - job or version state changed")
            
            logger.info(
                "chunks_saved_and_marked_indexed",
                document_version_id=document_version_id,
                chunk_count=len(chunk_records),
            )
        except Exception as e:
            logger.error(
                "mark_indexed_failed",
                document_version_id=document_version_id,
                error=str(e),
            )
            raise
    
    async def _mark_failed(
        self,
        job_id: str,
        document_version_id: str,
        error_message: str,
    ):
        """
        Mark job, version, and document as failed.
        
        Uses database function that:
        1. Verifies job is still running and owned by this worker
        2. Updates job status to 'failed' with error message
        3. Updates version status to 'failed'
        4. Updates document status to 'failed'
        """
        try:
            result = self.db.rpc(
                "mark_embedding_job_failed",
                {
                    "p_job_id": job_id,
                    "p_document_version_id": document_version_id,
                    "p_error_message": error_message,
                }
            ).execute()
            
            if not result.data or not result.data[0]:
                logger.warning(
                    "mark_failed_skipped",
                    job_id=job_id,
                    reason="job_or_version_state_changed",
                )
            else:
                logger.info(
                    "marked_as_failed",
                    job_id=job_id,
                    document_version_id=document_version_id,
                )
        except Exception as e:
            logger.error(
                "mark_failed_error",
                job_id=job_id,
                error=str(e),
            )
            # Don't raise - this is best-effort cleanup
