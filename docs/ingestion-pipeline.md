# Document ingestion (Phase 3)

## Flow

1. `POST /documents/upload` checks the file (type, signature, size, archive limits, duplicate hash), stores it and queues an `ingestion_jobs` row. Status: `uploaded`.
2. The worker (`python -m app.workers.ingestion_worker`) claims the job, parses in a separate time- and memory-limited process, screens the content and writes the report. Status: `validating`, then `pending_review` or `review_required`.
3. An admin approves or rejects. Approving a `review_required` document needs notes. Status: `approved_pending_index` or `rejected`.
4. Indexing (`indexing`, `indexed`) belongs to Phase 4.

**Without a running worker, documents stay `uploaded`.**

## Endpoints (under `/api/v1/documents/{id}`)

| Method | Path | Who |
|---|---|---|
| GET | `/preview?offset=&limit=` | active users |
| GET | `/validation` | active users |
| POST | `/approve`, `/reject` | admin |
| POST | `/retry` | uploader or admin |

## Setup

Apply `supabase/migrations/20261228200000_phase3_ingestion_hardening.sql` before starting the new code. Make yourself a reviewer:

```sql
UPDATE public.profiles SET role = 'admin' WHERE email = 'you@example.com';
```

## Not covered / limitations

OCR and antivirus scanning are not implemented. Contradiction and project-relevance checks are implemented as conservative heuristic review signals, not certainty classifications. Screening is pattern-based: it flags content for review and cannot prove a document is safe or factually correct. The memory limit applies on Linux/macOS only; on Windows the time and size limits still apply.
