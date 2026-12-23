# Project Intelligence AI

Project Intelligence AI is a Next.js and FastAPI knowledge platform for
authenticated teams. Phase 1 provides Supabase authentication and protected
routes. Phase 2 provides shared project management and private document
upload/version workflows.

For end users, read the [Phase 1–2 User Handbook](docs/user-handbook-phase1-2.md).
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

Document extraction, validation workflows, approvals, embeddings, semantic
search, citations, and RAG chat are later phases.

## Project Structure

```
project-intelligence-ai/
├── frontend/          # Next.js application
├── backend/           # FastAPI application
├── supabase/          # Database migrations and config
├── docs/              # Documentation
└── docker-compose.yml # Local development setup
```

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
- [ ] Phase 3: Document Processing and Validation
- [ ] Phase 4: Knowledge Base and Vector Search
- [ ] Phase  5: RAG Chat and Conversation History
- [ ] Phase 6: Advanced MVP Features

## License

Proprietary - Internal Use Only
