# Project Intelligence AI - Architecture

## System Overview

Project Intelligence AI is a chat-first knowledge platform built with a modern microservices architecture separating concerns between frontend, backend, database, and AI services.

## Architecture Layers

### 1. Frontend Layer (Next.js)
**Technology:** Next.js 14 with TypeScript, Tailwind CSS

**Responsibilities:**
- Render user interface
- Manage client-side state
- Handle user interactions
- Display real-time streaming responses
- File upload interface
- Document and project management UI

**Key Features:**
- Server-side rendering for optimal performance
- Client-side routing for smooth navigation
- Supabase Auth integration for authentication
- Protected routes with middleware
- Responsive design

### 2. Backend Layer (FastAPI)
**Technology:** Python 3.11+, FastAPI, Pydantic

**Responsibilities:**
- API request handling
- JWT token verification
- Business logic orchestration
- Document processing pipeline
- RAG query processing
- Background job management

**Key Components:**
- **API Endpoints:** RESTful APIs for all operations
- **Auth Middleware:** Token verification and user identification
- **Service Layer:** Business logic separation
- **Background Workers:** Async document processing

### 3. Data Layer (Supabase)
**Technology:** PostgreSQL 15, pgvector, Supabase Auth, Supabase Storage

**Responsibilities:**
- Persistent data storage
- User authentication
- File storage
- Vector similarity search
- Full-text search

**Key Features:**
- Row Level Security (RLS) for defense-in-depth
- JSONB for flexible metadata storage
- Vector embeddings for semantic search
- Full-text search with PostgreSQL
- Private storage buckets

### 4. AI Layer (Ollama)
**Technology:** Ollama, Local LLMs

**Responsibilities:**
- Text embedding generation
- Chat completions
- Local inference

**Models:**
- **Chat:** llama3.1:8b
- **Embeddings:** nomic-embed-text

## Data Flow

### Authentication Flow
```
User → Next.js → Supabase Auth
                      ↓
                 JWT Token
                      ↓
Next.js → FastAPI (verify token) → Supabase (validate)
                      ↓
              Authenticated Request
```

### Document Upload Flow
```
User uploads file → Next.js
                      ↓
              Supabase Storage
                      ↓
         Create document record
                      ↓
        Background ingestion job
                      ↓
     Parse → Validate → Chunk → Embed
                      ↓
         Store in document_chunks
```

### RAG Query Flow
```
User question → Next.js → FastAPI
                             ↓
                    Query Understanding
                             ↓
              ┌──────────────┴──────────────┐
              ↓                              ↓
       Semantic Search              Keyword Search
       (pgvector)                   (PostgreSQL FTS)
              ↓                              ↓
              └──────────────┬──────────────┘
                             ↓
                     Hybrid Retrieval
                             ↓
                        Reranking
                             ↓
                    Evidence Evaluation
                             ↓
              Generate Answer (Ollama)
                             ↓
                  Citation Validation
                             ↓
            Stream Response → Next.js → User
```

## Security Architecture

### Authentication
- Supabase Auth handles all authentication
- JWT tokens issued by Supabase
- Tokens validated on every backend request
- Service role key kept on backend only

### Authorization
- Active authenticated users share access to all projects and documents
- Conversations, messages, and feedback are private to their owner
- The backend checks profile activation; client roles cannot change it
- Backend enforces authenticated-user-only access
- Owner-scoped RLS policies protect private chat data
- Backend service-role queries for private chat data must filter by the verified JWT subject

### Data Security
- Private Supabase Storage buckets
- File validation before processing
- SHA-256 checksums for integrity
- Prompt injection detection
- Malicious content screening

## Scalability Considerations

### Current Architecture (MVP)
- Single backend instance
- Supabase managed database
- Local Ollama inference

### Future Enhancements
- Horizontal backend scaling
- Distributed task queue (Celery + Redis)
- Multiple Ollama instances
- Cloud GPU for faster inference
- CDN for static assets
- Database read replicas

## Technology Decisions

### Why Next.js?
- Server-side rendering for SEO and performance
- API routes for backend integration
- Strong TypeScript support
- Excellent developer experience

### Why FastAPI?
- High performance async support
- Automatic API documentation
- Strong typing with Pydantic
- Python ecosystem for AI/ML

### Why Supabase?
- Managed PostgreSQL with pgvector
- Built-in authentication
- File storage included
- Real-time capabilities
- Developer-friendly

### Why Ollama?
- Local inference (no API costs)
- Privacy-preserving
- Easy model management
- Good performance on consumer hardware

### Why LangGraph?
- Structured RAG workflow
- State management
- Error handling
- Observability

## Development Workflow

### Local Development
```
Terminal 1: Backend
cd backend
source venv/bin/activate
uvicorn app.main:app --reload

Terminal 2: Frontend  
cd frontend
npm run dev

Terminal 3: Ollama
ollama serve
```

### Docker Development
```
docker-compose up -d
```

### Testing
```
# Backend tests
cd backend
pytest

# Frontend (future)
cd frontend
npm test
```

## Deployment Architecture

### Production Setup (Recommended)
- **Frontend:** Vercel or similar Next.js hosting
- **Backend:** Docker container on cloud VPS
- **Database:** Supabase managed instance
- **AI:** Ollama on separate GPU instance
- **Queue:** Redis managed service

### Environment Variables
- Separate env files for dev/staging/prod
- Secrets managed via platform secret managers
- No secrets in code or version control
