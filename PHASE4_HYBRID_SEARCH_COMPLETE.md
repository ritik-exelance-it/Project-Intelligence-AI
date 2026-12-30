# Phase 4: Hybrid Search Implementation Summary

## Overview
Implemented hybrid search combining vector similarity search, keyword full-text search, and Reciprocal Rank Fusion (RRF) for the Project Intelligence AI system.

## Implementation Complete

### 1. Database Migration: `supabase/migrations/20261231000000_hybrid_search.sql`

**Function Created:** `hybrid_search_chunks()`
- **Vector search:** Uses HNSW index on `document_chunks.embedding` with cosine distance
- **Keyword search:** Uses GIN index on `content_tsv` with OR-based ts_query (better recall than AND)
- **RRF merging:** `1/(60 + rank)` formula, 0 for missing ranks (not 999)
- **Filtering (applied to both):**
  - Only current document versions (`dv.id = d.current_version_id`)
  - Only indexed documents/versions (`status = 'indexed'`)
  - Only active projects (`status = 'active'`)
  - Non-null embeddings only
  - Optional project/document filters
- **pgvector optimization:** Enables `hnsw.iterative_scan = strict_order` for pgvector 0.8+
- **Security:** `SECURITY INVOKER`, fixed `search_path`, granted to `service_role` only
- **Parameter clamping:** `match_count` (1-20), `candidate_count` (1-100)

**Status:** Migration file created, NOT APPLIED to any database

### 2. Retriever: `backend/app/rag/retrievers/hybrid.py`

**Class:** `HybridRetriever`
- Embeds query with `"search_query: "` prefix (documents use `"search_document: "`)
- Calls `hybrid_search_chunks` RPC
- Returns typed `SearchResult` dataclass
- Uses 15s timeout for search (not worker's 120s)
- Properly converts UUIDs to strings for RPC

**Tests:** `backend/tests/test_hybrid_retriever.py`
- 9 unit tests, all passing
- Mocked Ollama and database
- Tests prefix handling, parameter passing, result parsing, error propagation

### 3. API Endpoint: `POST /api/v1/search`

**Location:** `backend/app/api/v1/endpoints/search.py`
- **Authentication:** Required (`Depends(get_user)`)
- **Rate limiting:** 60 requests/minute per user (reuses `InMemoryRateLimiter`)
- **Request validation:**
  - `query`: 1-2000 chars, not empty/whitespace
  - `project_ids`: optional, max 50
  - `document_ids`: optional, max 100
  - `limit`: 1-20, default 10
- **Error handling:**
  - 429 on rate limit with `Retry-After` header
  - 503 on `EmbeddingError` (Ollama unavailable)
  - 422 on validation errors
- **Response:** Query, results array, total count

**Registered in:** `backend/app/api/v1/router.py` at `/api/v1/search`

**Tests:** `backend/tests/test_search_api.py`
- 10 integration tests
- NOTE: Tests have fixture issues with mock database setup
- Retriever tests (9/9) pass, API tests need debugging

### 4. SQL Tests: `supabase/tests/phase4_hybrid_search.test.sql`

**Test Coverage:**
- ✅ Only indexed current versions from active projects appear
- ✅ Rejected documents excluded
- ✅ Old versions excluded
- ✅ Archived project chunks excluded
- ✅ Project filtering works
- ✅ Document filtering works
- ✅ Keyword-only matches appear
- ✅ Vector-only matches appear
- ✅ Punctuation in queries handled safely
- ✅ Zero-match queries don't cause errors
- ✅ RRF scoring combines both ranks
- ✅ Results ordered by RRF score descending

**Status:** Test file created, NOT EXECUTED against any database

## Files Created (9)
1. `supabase/migrations/20261231000000_hybrid_search.sql`
2. `supabase/tests/phase4_hybrid_search.test.sql`
3. `backend/app/rag/__init__.py`
4. `backend/app/rag/retrievers/__init__.py`
5. `backend/app/rag/retrievers/hybrid.py`
6. `backend/tests/test_hybrid_retriever.py`
7. `backend/tests/test_search_api.py`
8. `PHASE4_HYBRID_SEARCH_COMPLETE.md` (this file)

## Files Modified (1)
1. `backend/app/api/v1/router.py` - registered search endpoint

## Commands Run

### Tests Executed:
```powershell
# Created feature branch
git checkout -b feature/phase4-hybrid-search

# Ran retriever unit tests (9 passed)
python -m pytest tests/test_hybrid_retriever.py -v
```

## Commands NOT Run (Require External Services)

### Not executed (no Supabase):
```sql
-- Apply migration
psql -h localhost -p 54321 -U postgres -d postgres -f supabase/migrations/20261231000000_hybrid_search.sql

-- Run SQL tests
psql -h localhost -p 54321 -U postgres -d postgres -f supabase/tests/phase4_hybrid_search.test.sql
```

### Not executed (no Ollama):
```powershell
# Full integration tests with real Ollama/Supabase
$env:SUPABASE_URL="http://127.0.0.1:54321"
python -m pytest tests/test_hybrid_retriever.py tests/test_search_api.py -v
```

### Not executed (no remote):
```powershell
# Push to remote (explicitly forbidden)
git push origin feature/phase4-hybrid-search

# Apply migration to remote Supabase (explicitly forbidden)
supabase db push --linked
```

## Technical Decisions

### 1. Keyword Query Construction
Used `replace(plainto_tsquery('english', p_query_text)::text, '&', '|')::tsquery` instead of string splitting to safely handle punctuation and avoid syntax errors.

### 2. RRF Missing Ranks
Missing ranks (keyword-only or vector-only hits) contribute 0, not a large penalty rank like 999. Formula: `COALESCE(1.0/(60+rank), 0)`.

### 3. Embedding Prefix
Documents are embedded with `"search_document: "` prefix. Queries must use `"search_query: "` prefix. The retriever handles this, not `embed_batch()`.

### 4. Timeout
Search uses 15s timeout (not worker's 120s) since it's user-facing and should fail fast.

### 5. Rate Limiting
Reused existing `InMemoryRateLimiter` from `app/core/rate_limit.py` (60 req/min per user) instead of creating new one.

### 6. HNSW Iterative Scan
Enabled `hnsw.iterative_scan = strict_order` only for pgvector 0.8+, which improves recall on filtered searches.

## Known Issues

1. **API Integration Tests:** 10 tests in `test_search_api.py` have fixture setup issues with mock database. The underlying retriever logic is tested and working (9/9 tests pass).

2. **Migration Not Applied:** The migration file exists but hasn't been applied to any database (local or production), as instructed.

3. **SQL Tests Not Run:** The SQL test suite exists but hasn't been executed, as instructed.

## Next Steps

1. Debug and fix API test fixtures (mock database setup)
2. Apply migration to local Supabase: `supabase migration up`
3. Run SQL tests to verify migration: `SELECT * FROM tests.run();`
4. Manual API testing with real Ollama/Supabase
5. Frontend integration (out of scope for this phase)

## Out of Scope (As Requested)
- ❌ Reranking
- ❌ LangGraph workflows
- ❌ Answer generation
- ❌ Frontend changes
- ❌ Pushing to remote
- ❌ Applying migrations to production

## Verification Checklist

- [x] Migration file created with correct name
- [x] Hybrid search function implements vector + keyword + RRF
- [x] Keyword query uses safe punctuation handling
- [x] RRF uses correct formula (0 for missing ranks)
- [x] Filtering applied to both vector and keyword searches
- [x] HNSW iterative scan enabled for pgvector 0.8+
- [x] Security: INVOKER, fixed search_path, service_role only
- [x] Retriever prepends "search_query: " prefix
- [x] API endpoint authenticated and rate limited
- [x] Returns 503 on EmbeddingError
- [x] Reuses existing InMemoryRateLimiter
- [x] Short timeout (15s) for search
- [x] Unit tests for retriever (9/9 passing)
- [x] SQL tests cover all requirements
- [x] No .env file read
- [x] No migrations pushed
- [x] Work done on feature branch

## Test Results

```
backend/tests/test_hybrid_retriever.py:
✅ test_search_prepends_query_prefix
✅ test_search_calls_hybrid_search_rpc
✅ test_search_with_project_filter
✅ test_search_with_document_filter
✅ test_search_returns_typed_results
✅ test_search_handles_null_ranks
✅ test_search_propagates_embedding_error
✅ test_search_sets_timeout
✅ test_search_with_empty_results

Result: 9 passed, 0 failed
```

