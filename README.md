# Project Intelligence AI

Project Intelligence AI is a Next.js and FastAPI knowledge platform for
authenticated teams. Phases 1-3 provide Supabase authentication and protected
routes, shared project management, document upload/version workflows,
background ingestion, trust validation, human review and approval/rejection.

For users, read the [Phase 1-3 User Handbook](user-handbook-phase1-2-3.md).
For security evidence, read the
[Phase 1–2 Security Audit](docs/security/phase1-2-audit-report.md).

## Technology Stack

- **Frontend**: Next.js with TypeScript
- **Backend**: FastAPI with Python
- **Database**: Supabase (PostgreSQL + pgvector)
- **Authentication**: Supabase Auth
- **AI**: Ollama (Local LLM and embeddings)
- **Orchestration**: LangGraph
- **Storage**: Supabase Storage

## Completed features

### Phase 1

- Invited-user email login
- Supabase JWT verification
- Active/deactivated account enforcement
- Protected frontend routes
- Private conversations and feedback
- Private Supabase Storage bucket

### Phase 2

- Shared project creation and listing
- Project document listing and upload
- PDF, DOCX, TXT, MD, XLSX, XLS, and CSV validation
- SHA-256 duplicate detection
- Server-managed document versions
- Private file metadata and storage paths

### Phase 3

- Background PDF, DOCX, TXT, Markdown, XLSX, XLS and CSV parsing
- Headings, paragraphs, tables, metadata and extracted-text preview
- File integrity, archive safety, duplicate, quality and extraction checks
- Prompt-injection, hidden-content and suspicious-link screening
- Validation reports and individual findings
- Worker job claiming, retries and stale-job recovery
- Admin approve/reject workflow
- Approval before indexing; rejected/current-version state enforcement
- Normal users cannot approve or reject
- Browser-tested review/details screen and mobile navigation/dialogs

Document chunking, embeddings, semantic search, citations and RAG chat are later
phases. Phase 3 indexing is intentionally not performed; approved documents
remain `approved_pending_index` until Phase 4/5 indexing is implemented.

## Project Structure

```
project-intelligence-ai/
├── frontend/          # Next.js application
├── backend/           # FastAPI application
├── supabase/          # Database migrations and config
├── phase3_test/       # Real API Phase 3 test runner
├── e2e/               # Playwright browser tests
├── docs/              # Documentation
└── docker-compose.yml # Local development setup
```

## E2E Browser Tests

Browser tests are located in `e2e/` and use Playwright with a safety guard to prevent
accidental writes to production databases.

### Test Modes

- **Default mode**: All URLs must be localhost/127.0.0.1. All specs except `phase4-readonly.spec.ts` run, including `phase4-search.spec.ts`, 
  which writes test data. This ensures test data is created only against local instances.
- **E2E_READONLY=1**: `SUPABASE_URL` may also be `*.supabase.co`, but `API_URL` and
  `FRONTEND_URL` must stay local. ONLY `phase4-readonly.spec.ts` runs.
- **Other E2E_READONLY values**: Tests are disabled (error).

**Important**: When running in default mode, the API and workers must ALSO be started
against your local Supabase instance, NOT against any cloud servers.

### Environment Variables

`E2E_READONLY` works only when set in the shell environment (PowerShell: `$env:E2E_READONLY='1'; npm test; Remove-Item Env:E2E_READONLY`),
not from `.env.test` file.

### Setup for Local Testing

1. Create `e2e/.env.test` from `e2e/.env.test.example`
2. Ensure all URLs point to local development:
   - `SUPABASE_URL=http://127.0.0.1:54321`
   - `API_URL=http://127.0.0.1:8000`
   - `FRONTEND_URL=http://127.0.0.1:3000`
3. The tests also require the backend API and workers running against local Supabase.

### Running Tests

```bash
cd e2e
npm test
```

### Safety Guarantee

The `env-guard.js` module ensures that:
- API and frontend URLs are always local (prevents hitting production APIs)
- Each mode runs only its own tests
- Malformed URLs like `supabase.co.evil.com` and `localhost.evil.com` are rejected

## Getting Started

### Prerequisites

- Node.js 18+ and npm/yarn
- Python 3.14+
- Docker and Docker Compose
- Supabase account
- Ollama installed locally

### Setup

1. Clone the repository.
2. Start local Supabase.
3. Copy `backend/.env.example` to `backend/.env` and
   `frontend/.env.local.example` to `frontend/.env.local`.
4. Use placeholders or local development credentials only.
5. Apply migrations and start Supabase.
6. Install backend and frontend dependencies.
7. Start the FastAPI and Next.js development servers.

Never commit real `.env` files or the Supabase service-role key.
See [Setup](docs/setup.md) and [Quick Start](QUICKSTART.md).

## Implementation Phases

- [x] Phase 1: Infrastructure and Authentication
- [x] Phase 2: Project and Document Management
- [x] Phase 3: Document Processing and Validation
- [ ] Phase 4: Knowledge Base and Vector Search
- [ ] Phase  5: RAG Chat and Conversation History
- [ ] Phase 6: Advanced MVP Features

## Verification

- Backend pytest: `213 passed, 2 skipped`
- Frontend lint: passed
- Frontend TypeScript check: passed
- Frontend production build: passed
- Real API Phase 3 script: all API checks passed, including worker stop/restart
- Playwright Chromium: 7 browser tests passed
- Browser console/network diagnostics were recorded for every test

See [Phase 3 Verification](docs/phase3-verification.md) for the test evidence
and what it means for users.

## License

Proprietary - Internal Use Only
