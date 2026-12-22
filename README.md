# Project Intelligence AI - MVP

A chat-first knowledge platform with RAG capabilities for intelligent document analysis and cross-project insights.

## Technology Stack

- **Frontend**: Next.js 14+ with TypeScript
- **Backend**: FastAPI with Python 3.11+
- **Database**: Supabase (PostgreSQL + pgvector)
- **Authentication**: Supabase Auth
- **AI**: Ollama (Local LLM and embeddings)
- **Orchestration**: LangGraph
- **Storage**: Supabase Storage

## Features

- Multi-format document processing (PDF, DOCX, TXT, MD, XLSX, CSV)
- Trust and security validation
- Human-in-the-loop approval workflow
- Project-specific and cross-project RAG
- Conversation history
- Source citations
- Answer feedback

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
- Python 3.11+
- Docker and Docker Compose
- Supabase account
- Ollama installed locally

### Setup

1. Clone the repository
2. Set up Supabase project (see docs/setup.md)
3. Configure environment variables
4. Run database migrations
5. Install dependencies
6. Start development servers

See detailed setup instructions in `docs/setup.md`.

## Implementation Phases

- [x] Phase 1: Infrastructure and Authentication
- [x] Phase 2: Project and Document Management
- [ ] Phase 3: Document Processing and Validation
- [ ] Phase 4: Knowledge Base and Vector Search
- [ ] Phase  5: RAG Chat and Conversation History
- [ ] Phase 6: Advanced MVP Features

## License

Proprietary - Internal Use Only
