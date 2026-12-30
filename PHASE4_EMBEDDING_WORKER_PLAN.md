# Phase 4: Embedding Worker Implementation Plan

## Objective
Build an embedding worker that processes approved documents, chunks them, generates embeddings using Ollama (nomic-embed-text), and stores them in `document_chunks` table for future RAG retrieval.

## Scope (What We're Building)
✅ Document parsing (extract text from approved documents)
✅ Structure-aware chunking with metadata preservation
✅ Embedding generation via Ollama nomic-embed-text (768 dimensions)
✅ Storage in document_chunks table with vectors
✅ Status management: approved_pending_index → indexing → indexed (or failed)
✅ Idempotent processing (no duplicate chunks on re-run)
✅ Retry mechanism for failures
✅ Process already approved documents
✅ Vector validation (ensure 768 dimensions)
✅ Mocked Ollama in tests

## Scope (What We're NOT Building Yet)
❌ Search/retrieval functionality (Phase 5)
❌ Reranking (Phase 5)
❌ RAG pipeline (Phase 5)
❌ Database migrations (will ask before pushing)
❌ Full document validation/security checks (Phase 3 - simplified version for now)

## Architecture

```
Approved Document Version
         ↓
   Parse Document
   (extract text, structure, metadata)
         ↓
   Chunk with chunk_blocks()
   (preserve headings, pages, tables)
         ↓
   Generate embedding_text()
   (prepare text for embedding)
         ↓
   Call Ollama nomic-embed-text
   (get 768-dim vector)
         ↓
   Validate embedding
   (check dimensions, values)
         ↓
   Save to document_chunks
   (with metadata, deduplication)
         ↓
   Update document_version status
   (approved_pending_index → indexed)
```

## Database Schema (Already Exists)

### document_chunks
```sql
CREATE TABLE document_chunks (
    id UUID PRIMARY KEY,
    document_version_id UUID REFERENCES document_versions(id),
    project_id UUID REFERENCES projects(id),
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,           -- Full chunk text
    heading_path TEXT,                -- "Chapter 1 > Section 1.2"
    page_number INTEGER,              -- Source page
    metadata JSONB DEFAULT '{}'::jsonb, -- Additional context
    embedding vector(768),            -- nomic-embed-text output
    content_tsv tsvector,            -- Full-text search (auto-generated)
    created_at TIMESTAMPTZ DEFAULT NOW()
);
```

### document_versions (status transitions)
```sql
-- Statuses for embedding pipeline:
-- 'approved_pending_index' -> Ready for embedding
-- 'indexing'              -> Currently processing
-- 'indexed'               -> Successfully embedded
-- 'failed'                -> Embedding failed (can retry)
```

## Component Design

### 1. Document Parsers (`backend/app/ingestion/extractors/`)

**Purpose:** Extract structured content from various file formats

**Files to Create:**
- `pdf.py` - PyMuPDF parser
- `docx.py` - python-docx parser
- `text.py` - Plain text/markdown parser
- `spreadsheet.py` - openpyxl/pandas parser
- `base.py` - Base parser interface

**Output Schema:**
```python
@dataclass
class ParsedDocument:
    text: str                           # Full text content
    blocks: List[DocumentBlock]         # Structured blocks
    metadata: Dict[str, Any]            # Document metadata

@dataclass
class DocumentBlock:
    text: str                           # Block content
    block_type: str                     # 'paragraph', 'heading', 'table', etc.
    page_number: Optional[int]          # Source page
    heading_path: Optional[str]         # Current heading hierarchy
    metadata: Dict[str, Any]            # Block-specific metadata
```

**Key Features:**
- Preserve page numbers
- Track heading hierarchy (H1 > H2 > H3)
- Extract tables as structured text
- Handle multi-page documents
- Capture document metadata (title, author, dates)

### 2. Structure-Aware Chunker (`backend/app/ingestion/chunker.py`)

**Purpose:** Split parsed documents into semantic chunks while preserving structure

**Key Function:**
```python
def chunk_blocks(
    blocks: List[DocumentBlock],
    max_chunk_size: int = 1000,
    min_chunk_size: int = 100,
    overlap: int = 50
) -> List[DocumentChunk]:
    """
    Chunk document blocks with structure awareness.
    
    Rules:
    - Don't split within headings or tables
    - Preserve heading hierarchy in each chunk
    - Maintain page number context
    - Add overlap for context continuity
    """
```

**Output:**
```python
@dataclass
class DocumentChunk:
    content: str                        # Full chunk text
    chunk_index: int                    # Order in document (0, 1, 2...)
    heading_path: Optional[str]         # "Chapter 1 > Section 1.2"
    page_number: Optional[int]          # Primary page number
    metadata: Dict[str, Any]            # Additional context
```

**Chunking Strategy:**
1. Respect document structure (don't break headings/tables)
2. Keep related paragraphs together under same heading
3. Target ~1000 chars per chunk (configurable)
4. Add 50-char overlap between chunks
5. Preserve heading path in each chunk

### 3. Embedding Text Preparation (`backend/app/ingestion/chunker.py`)

**Purpose:** Prepare chunk text for embedding (add context)

**Key Function:**
```python
def embedding_text(chunk: DocumentChunk) -> str:
    """
    Generate embedding-optimized text from chunk.
    
    Adds metadata context for better retrieval:
    - Heading path prefix
    - Page number context
    - Main content
    
    Example output:
    "Section: Chapter 1 > Introduction. Page 5. This is the main content..."
    """
```

**Output Format:**
```
Heading: {heading_path}. Page: {page_number}. {content}
```

### 4. Ollama Embedding Client (`backend/app/ai/embeddings.py`)

**Purpose:** Generate embeddings via Ollama API

**Key Function:**
```python
class OllamaEmbeddings:
    def __init__(self, base_url: str, model: str = "nomic-embed-text"):
        self.base_url = base_url
        self.model = model
    
    async def embed_text(self, text: str) -> List[float]:
        """
        Generate embedding for single text.
        
        Returns:
            List of 768 floats (nomic-embed-text dimension)
        """
    
    async def embed_batch(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for multiple texts.
        Batches requests for efficiency.
        """
    
    def validate_embedding(self, embedding: List[float]) -> bool:
        """
        Verify embedding has correct dimensions and valid values.
        
        Checks:
        - Length is exactly 768
        - All values are floats
        - No NaN or infinity values
        """
```

**API Endpoint:**
```
POST http://localhost:11434/api/embeddings
{
  "model": "nomic-embed-text",
  "prompt": "text to embed"
}

Response:
{
  "embedding": [0.123, 0.456, ..., 0.789]  // 768 values
}
```

### 5. Embedding Worker (`backend/app/workers/embedding_worker.py`)

**Purpose:** Background worker that processes approved documents

**Key Functions:**
```python
class EmbeddingWorker:
    async def process_approved_documents(self):
        """
        Main worker loop:
        1. Find approved documents (status = 'approved_pending_index')
        2. Process each document
        3. Handle errors and retries
        """
    
    async def process_document_version(self, version_id: str):
        """
        Process single document version:
        1. Update status to 'indexing'
        2. Fetch file from storage
        3. Parse document
        4. Chunk document
        5. Generate embeddings
        6. Save to document_chunks (with deduplication)
        7. Update status to 'indexed'
        """
    
    async def cleanup_existing_chunks(self, version_id: str):
        """
        Delete existing chunks for this version (idempotency).
        Allows safe re-processing without duplicates.
        """
```

**Worker Flow:**
```python
while True:
    # 1. Find work
    pending_docs = get_approved_pending_index_documents()
    
    for doc in pending_docs:
        try:
            # 2. Update status
            update_status(doc, 'indexing')
            
            # 3. Process
            await process_document(doc)
            
            # 4. Mark complete
            update_status(doc, 'indexed')
            
        except Exception as e:
            # 5. Handle failure
            log_error(e)
            increment_retry_count(doc)
            
            if retry_count < MAX_RETRIES:
                update_status(doc, 'approved_pending_index')  # Retry
            else:
                update_status(doc, 'failed')
    
    # 6. Sleep before next iteration
    await asyncio.sleep(10)
```

### 6. Deduplication Strategy

**Problem:** Re-running the worker should not create duplicate chunks

**Solution:**
```python
async def save_chunks_idempotent(version_id: str, chunks: List[DocumentChunk]):
    """
    1. Delete existing chunks for this version_id
    2. Insert new chunks
    3. Transaction ensures atomicity
    """
    async with db.transaction():
        # Delete old chunks
        await db.execute(
            "DELETE FROM document_chunks WHERE document_version_id = $1",
            version_id
        )
        
        # Insert new chunks
        await db.executemany(
            "INSERT INTO document_chunks (...) VALUES (...)",
            chunks
        )
```

**Alternative (if we want history):**
```python
# Mark old chunks as superseded instead of deleting
await db.execute(
    "UPDATE document_chunks SET superseded_at = NOW() 
     WHERE document_version_id = $1 AND superseded_at IS NULL",
    version_id
)
```

## Implementation Files

### New Files to Create

```
backend/app/
├── ingestion/
│   ├── __init__.py
│   ├── chunker.py                  # chunk_blocks(), embedding_text()
│   ├── extractors/
│   │   ├── __init__.py
│   │   ├── base.py                 # Base parser interface
│   │   ├── pdf.py                  # PyMuPDF parser
│   │   ├── docx.py                 # python-docx parser
│   │   ├── text.py                 # Text/Markdown parser
│   │   └── spreadsheet.py          # Excel/CSV parser
│   └── parser.py                   # Unified parser dispatcher
│
├── ai/
│   ├── __init__.py
│   ├── embeddings.py               # OllamaEmbeddings client
│   └── model_config.py             # Model configurations
│
├── workers/
│   ├── __init__.py
│   └── embedding_worker.py         # Main background worker
│
└── services/
    └── embedding_service.py        # Embedding business logic

backend/tests/
├── unit/
│   ├── test_chunker.py             # Chunking logic tests
│   ├── test_extractors.py          # Parser tests
│   └── test_embeddings.py          # Embedding client tests (mocked)
│
└── integration/
    └── test_embedding_worker.py    # End-to-end worker tests
```

### Dependencies to Add (requirements.txt)

```txt
# Document parsing
PyMuPDF==1.23.21                    # PDF parsing
python-docx==1.1.0                  # DOCX parsing
openpyxl==3.1.2                     # Excel parsing
pandas==2.2.0                       # CSV/data processing
markdown==3.5.2                     # Markdown parsing

# Already have these (verify versions)
httpx==0.26.0                       # Ollama HTTP client
tenacity==8.2.3                     # Retry logic
```

## Configuration

### Environment Variables (.env)

```env
# Ollama Configuration (already exists)
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_EMBEDDING_MODEL=nomic-embed-text

# Embedding Configuration (new)
EMBEDDING_DIMENSION=768
CHUNK_SIZE=1000
CHUNK_OVERLAP=50
MIN_CHUNK_SIZE=100

# Worker Configuration (new)
EMBEDDING_WORKER_INTERVAL=10        # Seconds between polling
MAX_EMBEDDING_RETRIES=3             # Max retry attempts
EMBEDDING_BATCH_SIZE=10             # Process N docs per iteration
```

## Testing Strategy

### 1. Unit Tests (Mocked Ollama)

```python
# test_embeddings.py
@pytest.fixture
def mock_ollama(monkeypatch):
    """Mock Ollama API responses"""
    async def mock_embed(self, text):
        # Return fake 768-dim vector
        return [0.1] * 768
    
    monkeypatch.setattr(OllamaEmbeddings, 'embed_text', mock_embed)

def test_embedding_dimension(mock_ollama):
    """Test that embeddings have correct dimension"""
    embeddings = OllamaEmbeddings()
    result = await embeddings.embed_text("test")
    assert len(result) == 768

def test_chunker_preserves_structure():
    """Test that chunker respects document structure"""
    blocks = [
        DocumentBlock(text="# Heading 1", block_type="heading"),
        DocumentBlock(text="Paragraph 1", block_type="paragraph"),
    ]
    chunks = chunk_blocks(blocks)
    assert "# Heading 1" in chunks[0].content

def test_no_duplicate_chunks_on_rerun():
    """Test idempotency - re-processing doesn't duplicate"""
    # Process once
    await process_document_version(version_id)
    count1 = count_chunks(version_id)
    
    # Process again
    await process_document_version(version_id)
    count2 = count_chunks(version_id)
    
    assert count1 == count2  # Same count
```

### 2. Integration Tests

```python
# test_embedding_worker.py
async def test_full_embedding_pipeline(test_db, mock_ollama):
    """Test complete pipeline from document to chunks"""
    # 1. Create approved document
    doc = await create_test_document(status='approved_pending_index')
    
    # 2. Run worker
    await worker.process_document_version(doc.id)
    
    # 3. Verify chunks created
    chunks = await get_chunks(doc.id)
    assert len(chunks) > 0
    assert all(len(chunk.embedding) == 768 for chunk in chunks)
    
    # 4. Verify status updated
    doc = await get_document_version(doc.id)
    assert doc.status == 'indexed'
```

### 3. Test Fixtures

```python
# conftest.py
@pytest.fixture
def sample_pdf_path():
    """Path to test PDF file"""
    return "tests/fixtures/sample.pdf"

@pytest.fixture
def sample_docx_path():
    """Path to test DOCX file"""
    return "tests/fixtures/sample.docx"

@pytest.fixture
async def approved_document(test_db):
    """Create approved document ready for embedding"""
    return await create_test_document(
        status='approved_pending_index',
        filename='test.pdf'
    )
```

## Status Workflow

```
Document Version Statuses:

uploaded
   ↓
processing (Phase 3 - parsing/validation)
   ↓
pending_review (Phase 3 - awaiting approval)
   ↓
approved_pending_index ← [START HERE - Phase 4]
   ↓
indexing (currently embedding)
   ↓
indexed (ready for search) ← [END HERE - Phase 4]
   ↓
OR
   ↓
failed (embedding failed, can retry)
```

## Error Handling & Retry Logic

```python
class EmbeddingError(Exception):
    """Base exception for embedding errors"""
    pass

class ParseError(EmbeddingError):
    """Failed to parse document"""
    pass

class ChunkingError(EmbeddingError):
    """Failed to chunk document"""
    pass

class OllamaConnectionError(EmbeddingError):
    """Failed to connect to Ollama"""
    retriable = True

class InvalidEmbeddingError(EmbeddingError):
    """Embedding has wrong dimensions"""
    retriable = False

# Retry decorator
@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type(OllamaConnectionError),
    reraise=True
)
async def generate_embedding_with_retry(text: str):
    """Generate embedding with automatic retry on connection errors"""
    return await ollama.embed_text(text)
```

## Performance Considerations

### Batching
```python
# Process multiple documents in parallel
async def process_batch(doc_ids: List[str]):
    tasks = [process_document_version(doc_id) for doc_id in doc_ids]
    await asyncio.gather(*tasks, return_exceptions=True)
```

### Embedding Batch Requests
```python
# Send multiple texts to Ollama at once
async def embed_chunks_batch(chunks: List[DocumentChunk]):
    texts = [embedding_text(chunk) for chunk in chunks]
    
    # Process in batches of 10
    embeddings = []
    for i in range(0, len(texts), 10):
        batch = texts[i:i+10]
        batch_embeddings = await ollama.embed_batch(batch)
        embeddings.extend(batch_embeddings)
    
    return embeddings
```

## Validation Checks

### Pre-Processing Validation
- File exists in Supabase Storage
- Document version status is 'approved_pending_index'
- File is readable and not corrupted

### Post-Processing Validation
- All embeddings have exactly 768 dimensions
- No NaN or infinity values in embeddings
- All chunks have content (not empty)
- Chunk indices are sequential (0, 1, 2...)
- Each chunk has document_version_id and project_id

### Database Integrity
- Foreign key constraints respected
- No orphaned chunks
- Status transitions are valid

## Running the Worker

### Development (Manual)
```bash
cd backend
python -m app.workers.embedding_worker
```

### Production (Systemd/Docker)
```yaml
# docker-compose.yml
embedding-worker:
  build: ./backend
  command: python -m app.workers.embedding_worker
  depends_on:
    - ollama
  environment:
    - OLLAMA_BASE_URL=http://ollama:11434
  restart: unless-stopped
```

## Success Criteria

✅ Worker finds approved documents automatically
✅ Documents are parsed correctly (all 6 file types)
✅ Chunks preserve structure (headings, pages, tables)
✅ Embeddings generated with 768 dimensions
✅ Chunks saved to database with correct metadata
✅ Status updates correctly (approved_pending_index → indexed)
✅ Failed documents marked with error message
✅ Retry logic works for transient failures
✅ No duplicate chunks on re-run
✅ All tests pass with mocked Ollama
✅ Already approved documents are processed

## Timeline Estimate

- Parsers (4 file types): 2-3 hours
- Chunker with structure awareness: 1-2 hours
- Ollama embedding client: 1 hour
- Worker loop and status management: 2 hours
- Deduplication and idempotency: 1 hour
- Tests with mocked Ollama: 2-3 hours
- Integration and testing: 2 hours

**Total: ~10-13 hours of development**

## Questions Before Implementation

1. **Chunk size:** 1000 chars with 50 char overlap OK? Or different values?
2. **Batch size:** Process 10 documents per worker iteration OK?
3. **Worker interval:** Poll every 10 seconds OK? Or faster/slower?
4. **Max retries:** 3 attempts before marking as 'failed' OK?
5. **Deduplication:** Delete old chunks or mark as superseded?
6. **Status for already uploaded docs:** Should I add a migration helper to mark existing approved docs as 'approved_pending_index'? Or manual SQL script?

## Next Steps After Approval

1. Create file structure and base classes
2. Implement parsers (starting with PDF and text)
3. Build chunker with structure awareness
4. Create Ollama embedding client
5. Build embedding worker with status management
6. Add deduplication logic
7. Write comprehensive tests
8. Test with real documents
9. Document usage and monitoring

---

**Ready to proceed? Please approve or suggest changes to this plan.**
