# Phase 4 Embedding Worker Current State

## Implemented

- `app/ai/embeddings.py`
  - Uses Ollama `POST /api/embed`.
  - Sends `truncate:false`.
  - Validates exactly 768 finite dimensions.
  - Raises `EmbeddingError` for temporary HTTP failures.
  - Raises `InvalidEmbeddingError` for wrong output/model behavior.
- `app/ingestion/chunker.py`
  - Structure-aware chunks preserve heading paths, pages, tables, code, lists,
    overlap, and metadata.
  - `embedding_text` adds `search_document:` before heading path/content.
- `app/workers/embedding_worker.py`
  - Claims `embed` jobs through `claim_ingestion_job`.
  - Downloads/parses the stored file.
  - Chunks and embeds batches of 16.
  - Heartbeats the job lease.
  - Calls `complete_embed_job`.
  - Calls `fail_ingestion_job` for failures.
  - Recovers stale jobs before claims.
  - Stops processing a lost lease.
- `supabase/migrations/20261230000000_embed_jobs.sql`
  - Adds the approval trigger and existing-approved backfill.
  - Adds `complete_embed_job`.
  - Updates retry behavior for approved failed versions.
  - Adds active embed-job uniqueness.
  - Revokes browser execution of server-only functions.

## Actual status flow

The worker does not set `indexing`. The current flow is:

`approved_pending_index` -> running embed job -> `indexed`

The job itself has `pending/running/completed/failed/cancelled` states.

## Superseded versions

`complete_embed_job` checks that the version is still current and
`approved_pending_index`. If not, it cancels the job as superseded and does not
index it.

## Tests

- `backend/tests/test_embedding_worker.py` uses MockTransport and mocked DB.
- `supabase/tests/phase4_embed_jobs.test.sql` tests approval queue, retry,
  stale attempt rejection, completion, superseded version, and privileges.
- Full pytest current result: 245 passed, 2 skipped.

## Historical names not present

The current master code does not contain `EmbeddingService`,
`replace_chunks_and_mark_indexed`, or `mark_embedding_job_failed`.
The current worker uses `process_job`, `complete_embed_job`, and
`fail_ingestion_job`.
