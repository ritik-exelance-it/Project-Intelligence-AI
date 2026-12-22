# Database Schema

## Overview

The database schema supports the complete document ingestion, validation, approval, and RAG pipeline.

## Entity Relationship Diagram

```
profiles
   ↓
   ├── projects (created_by)
   │      ↓
   │      ├── documents (project_id)
   │      │      ↓
   │      │      └── document_versions (document_id)
   │      │             ↓
   │      │             ├── validation_reports (document_version_id)
   │      │             │      ↓
   │      │             │      └── validation_checks (report_id)
   │      │             │
   │      │             ├── document_approvals (document_version_id)
   │      │             │
   │      │             ├── document_chunks (document_version_id, project_id)
   │      │             │
   │      │             └── ingestion_jobs (document_version_id)
   │      │
   │      └── conversations (project_id, user_id)
   │             ↓
   │             └── messages (conversation_id)
   │                    ↓
   │                    └── message_feedback (message_id, user_id)
   │
   └── document_approvals (reviewer_id)
```

## Tables

### profiles
User profile information linked to Supabase Auth.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key (references auth.users) |
| full_name | VARCHAR(255) | User's full name |
| email | VARCHAR(255) | User's email address |
| is_active | BOOLEAN | Account active status |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Last update timestamp |

### projects
Project metadata and configuration.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| name | VARCHAR(255) | Project name |
| slug | VARCHAR(255) | URL-safe identifier (unique) |
| description | TEXT | Project description |
| objectives | TEXT | Project objectives |
| tech_stack | JSONB | Technology stack information |
| status | VARCHAR(50) | Project status (active, archived, etc.) |
| created_by | UUID | Creator user ID |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Last update timestamp |

### documents
Logical document records.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| project_id | UUID | Associated project |
| title | VARCHAR(500) | Document title |
| description | TEXT | Document description |
| current_version_id | UUID | Current version reference |
| status | VARCHAR(50) | Document status |
| uploaded_by | UUID | Uploader user ID |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Last update timestamp |

### document_versions
File versions with extracted content.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| document_id | UUID | Parent document |
| version_number | INTEGER | Version number |
| original_filename | VARCHAR(500) | Original file name |
| storage_path | TEXT | Supabase Storage path |
| mime_type | VARCHAR(100) | File MIME type |
| file_size | BIGINT | File size in bytes |
| sha256_hash | VARCHAR(64) | File integrity hash |
| extracted_text | TEXT | Extracted text content |
| extraction_metadata | JSONB | Extraction metadata (pages, tables, etc.) |
| status | VARCHAR(50) | Processing status |
| created_at | TIMESTAMPTZ | Creation timestamp |

### validation_reports
Document validation summary reports.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| document_version_id | UUID | Associated document version |
| overall_status | VARCHAR(50) | Overall validation status |
| risk_level | VARCHAR(50) | Risk assessment (low, medium, high) |
| summary | TEXT | Validation summary |
| created_at | TIMESTAMPTZ | Creation timestamp |

### validation_checks
Individual validation check results.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| report_id | UUID | Parent validation report |
| check_name | VARCHAR(100) | Name of the check |
| status | VARCHAR(50) | Check result (passed, failed, warning) |
| severity | VARCHAR(50) | Severity level |
| details | TEXT | Detailed findings |
| metadata | JSONB | Additional check metadata |
| created_at | TIMESTAMPTZ | Creation timestamp |

### document_approvals
Human review decisions.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| document_version_id | UUID | Reviewed document version |
| reviewer_id | UUID | Reviewer user ID |
| decision | VARCHAR(50) | Approval decision (approved, rejected) |
| reviewer_notes | TEXT | Review comments |
| created_at | TIMESTAMPTZ | Creation timestamp |

### document_chunks
RAG chunks with embeddings.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| document_version_id | UUID | Source document version |
| project_id | UUID | Associated project |
| chunk_index | INTEGER | Chunk order in document |
| content | TEXT | Chunk text content |
| heading_path | TEXT | Heading hierarchy |
| page_number | INTEGER | Source page number |
| metadata | JSONB | Additional metadata |
| embedding | VECTOR(768) | Text embedding vector |
| content_tsv | TSVECTOR | Full-text search vector |
| created_at | TIMESTAMPTZ | Creation timestamp |

### ingestion_jobs
Background processing jobs.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| document_version_id | UUID | Target document version |
| job_type | VARCHAR(50) | Job type (parse, validate, chunk, embed) |
| status | VARCHAR(50) | Job status (pending, running, completed, failed) |
| attempts | INTEGER | Number of attempts |
| error_message | TEXT | Error details if failed |
| started_at | TIMESTAMPTZ | Start timestamp |
| completed_at | TIMESTAMPTZ | Completion timestamp |
| created_at | TIMESTAMPTZ | Creation timestamp |

### conversations
Chat conversation sessions.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| user_id | UUID | Conversation owner |
| project_id | UUID | Associated project (NULL for all-projects) |
| title | VARCHAR(500) | Conversation title |
| scope | VARCHAR(50) | Search scope (project, all_projects, comparison) |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Last message timestamp |

### messages
Individual chat messages.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| conversation_id | UUID | Parent conversation |
| role | VARCHAR(50) | Message role (user, assistant) |
| content | TEXT | Message content |
| citations | JSONB | Source citations array |
| metadata | JSONB | Additional metadata |
| created_at | TIMESTAMPTZ | Creation timestamp |

### message_feedback
User feedback on AI responses.

| Column | Type | Description |
|--------|------|-------------|
| id | UUID | Primary key |
| message_id | UUID | Rated message |
| user_id | UUID | Feedback provider |
| rating | VARCHAR(50) | Rating (positive, negative) |
| comment | TEXT | Optional feedback comment |
| created_at | TIMESTAMPTZ | Creation timestamp |

## Indexes

All foreign keys have indexes for query performance:
- Project lookups
- Document associations
- Conversation retrieval
- Citation references

Special indexes:
- **HNSW index** on `document_chunks.embedding` for fast vector similarity search
- **GIN index** on `document_chunks.content_tsv` for full-text search
- **Unique index** on `projects.slug` for URL-safe lookups
- **Index** on `document_versions.sha256_hash` for duplicate detection

## Row Level Security (RLS)

All tables have RLS enabled. Authenticated users share project and document data
as required by the MVP. Client roles cannot update profiles; trusted backend
operations manage activation state.

Conversations are visible only to their owner. Messages and feedback are
accessible only when their parent conversation belongs to the authenticated
user. The `anon` and `authenticated` roles have no direct table privileges for
these three chat tables; owner checks remain in RLS as defense in depth.

## Triggers

- **updated_at triggers** on profiles, projects, documents, conversations
- **content_tsv trigger** on document_chunks for automatic full-text search indexing
