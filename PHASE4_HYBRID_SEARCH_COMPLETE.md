# Phase 4 Hybrid Search Current State

## Implemented

- `supabase/migrations/20261231000000_hybrid_search.sql`
  - Creates `hybrid_search_chunks`.
  - Combines vector cosine search and PostgreSQL full-text search with RRF.
  - Filters current indexed versions, indexed documents, active projects,
    non-null embeddings, and optional project/document filters.
  - Clamps match count to 1-20 and candidate count to 1-100.
  - Uses `SECURITY INVOKER`, fixed search path, and service-role-only execute.
  - Casts RRF score to `double precision`.
- `backend/app/rag/retrievers/hybrid.py`
  - Adds `search_query:` to the query.
  - Embeds with nomic-embed-text.
  - Calls `hybrid_search_chunks`.
  - Converts UUID filters to strings.
  - Preserves empty filter arrays.
  - Closes only a client that the retriever created.
- `backend/app/api/v1/endpoints/search.py`
  - Requires active authenticated profile.
  - Validates query/filters/limit.
  - Rate limits 60/minute per user.
  - Returns 503 for Ollama embedding failures.
  - Returns safe 503 for database/RPC errors.
  - Logs error type/code only, not exception text.
  - Closes the owned embedding client in `finally`.
- `backend/app/api/v1/router.py`
  - Registers POST `/api/v1/search`.

## Prefixes

Document embeddings use `search_document:` from `embedding_text`.
Search query embeddings use `search_query:` from `HybridRetriever`.
These are the matching nomic embedding prefixes.

## Empty filters

`project_ids=[]` and `document_ids=[]` remain empty arrays and are passed to
the RPC. SQL `ANY([])` yields no rows rather than all rows.

## Migration state

`20261230000000_embed_jobs.sql` and `20261231000000_hybrid_search.sql` are
applied to the hosted production project according to the read-only migration
list run during the Phase 4 audit.

## Tests

- `backend/tests/test_hybrid_retriever.py` uses mocked Ollama/database.
- `backend/tests/test_search_api.py` uses mocked Ollama/fake database.
- `backend/tests/test_search_api.py` now tests database/RPC 503 handling and
  owned client cleanup.
- `supabase/tests/phase4_hybrid_search.test.sql` is a local pgTAP test.
- It uses exact/failing assertions for vector-only, punctuation, and zero-match
  queries instead of `COUNT(*) >= 0`.
- Full pytest current result: 245 passed, 2 skipped.

## Not implemented

- FlashRank reranking is listed in the Master Blueprint but no implementation
  exists in this Phase 4 code.
- Project membership authorization is not enforced by search; any active
  signed-in user can search active projects.
- No vector similarity cutoff exists.
