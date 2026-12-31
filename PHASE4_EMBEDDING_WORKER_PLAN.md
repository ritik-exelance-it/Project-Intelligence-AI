# Phase 4 Embedding Worker Plan and Current State

## Current implementation

- Approved current document versions queue `embed` jobs.
- `app/workers/embedding_worker.py` polls `claim_ingestion_job` for `job_type='embed'`.
- The worker downloads the stored file, parses it, chunks it with `chunk_blocks`,
  creates `search_document:` embedding text, and embeds batches of 16.
- Ollama `nomic-embed-text` returns 768-dimensional vectors.
- `complete_embed_job` atomically replaces chunks and marks version/document indexed.
- Transient embedding failures are requeued by `fail_ingestion_job`.
- Permanent invalid embedding failures are marked permanent.
- Stale running jobs are recovered before each claim.
- A job whose version is no longer current/approved is cancelled as superseded.

## Status behavior

The current code does not set a separate `indexing` status. The actual flow is:

`approved_pending_index` -> embed job running -> `indexed`

On failure, `fail_ingestion_job` marks the version/document failed after the
maximum attempts. Retry of an approved failed document queues another embed job.

## Migration state

`20261230000000_embed_jobs.sql` is applied to the hosted production project.
It adds the embed-job trigger, backfill, complete function, retry behavior,
permissions, and active embed-job uniqueness index.

## Tests

- `backend/tests/test_embedding_worker.py` uses MockTransport for Ollama HTTP
  behavior and a mocked database.
- `supabase/tests/phase4_embed_jobs.test.sql` is a local integration test.
- The full pytest suite currently reports 245 passed, 2 skipped.

## Not in this worker

- Search/retrieval is handled by the hybrid search endpoint and RPC.
- Reranking is not implemented.
- The worker does not set `indexing`.
