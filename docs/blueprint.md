**Phase 1: Database, Storage ****&**** Auth Foundation**

**Target Files:** supabase/migrations/, supabase/seed.sql, backend/app/core/security.py, backend/app/core/supabase.py

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **Database Schema ****&**** Migrations (12 tables, UUIDs, ****VECTOR(****768), HNSW indexes, ****tsvector**** full-text search)** | **Claude (Free Web)** or **Gemini 2.5 Pro (AI Studio)** | Excels at complex relational SQL, ensuring all foreign keys (document_versions, document_chunks, conversations) and RLS policies have zero syntax or dependency errors. |
| **JWT Auth ****&**** ****FastAPI**** Security (deps.py, ****Supabase**** token verification, ****service_role**** isolation)** | **Google Antigravity** (or **Kiro**) | Agentic IDEs verify imports and test the FastAPI Depends(get_current_user) middleware directly against your local environment. |

**Phase 2: ChatGPT-Style UI ****&**** Project/Document Interfaces**

**Target Files:** frontend/app/(auth)/, frontend/app/(application)/, frontend/components/

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **UI Layout ****&**** Visual Components (Left sidebar, CO.GPT chat screen, project selector, citation cards, feedback thumbs)** | **v0.dev (Free Tier)** | Upload your CO.GPT screenshot directly into v0 to generate clean Next.js App Router + Tailwind + shadcn/ui components in one shot. |
| **Frontend API Client ****&**** SSE Streaming (lib/****api-client.ts****, hooks/****useChatStream.ts****, ****Supabase**** @supabase/ssr)** | **VS Code + GitHub Copilot (Free)** | Best for fast inline TypeScript autocompletion when wiring fetch SSE stream readers and JWT headers to your UI components. |

**Phase 3: Document Ingestion, Parsing ****&**** Trust Validation**

**Target Files:** backend/app/ingestion/, backend/app/workers/ingestion_worker.py

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **Multi-Format Parsers (extractors/pdf.py, docx.py, text.py, spreadsheet.py preserving pages, headings ****&**** tables)** | **Google Antigravity** (or **VS Code + Cline** with **DeepSeek V3**) | Handles multi-file scaffolding across PyMuPDF, python-docx, and openpyxl while maintaining a unified output schema. |
| **File ****&**** Security Validation (validator.py, trust_checker.py: magic-byte checks, ZIP-bomb limits, prompt-injection ****&**** suspicious URL detection)** | **Claude (Free Web)** or **DeepSeek R1 (OpenRouter Free)** | Reasoning models catch subtle security edge cases (e.g., hidden instructions in PDF metadata or oversized DOCX XML expansions) and generate structured validation_reports. |
| **Background Worker ****&**** Human Approval Flow (ingestion_worker.py, reviews.py state transitions)** | **Google Antigravity** (or **Kiro**) | Writes safe PostgreSQL queue polling (FOR UPDATE SKIP LOCKED) and state machine transitions (pending_review -> approved_pending_index -> indexed). |

**Phase 4: Knowledge Base, Embeddings ****&**** Hybrid Retrieval**

**Target Files:** backend/app/ingestion/chunker.py, backend/app/ai/embeddings.py, backend/app/rag/retrievers/

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **Structure-Aware ****Chunker**** (chunker.py keeping headings, page numbers, and Markdown tables intact)** | **Claude (Free Web)** | Superior at writing recursive text-splitting logic that respects section hierarchies and prevents splitting tables mid-row. |
| **Hybrid Search ****&**** RRF Fusion (semantic.py, keyword.py, hybrid.py + PostgreSQL RPC function)** | **DeepSeek R1 (OpenRouter Free)** via **VS Code Cline** | Best at writing the exact SQL Reciprocal Rank Fusion (RRF) query combining pgvector cosine similarity and PostgreSQL ts_rank with project_id filters. |
| **Local Runtime Models (Not coding tools—these run inside your app for free)** | **Ollama**** (nomic-embed-text)** + **FlashRank** (Python) | nomic-embed-text generates 768-dim vectors locally; FlashRank reranks top chunks on CPU with zero API cost. |

**Phase 5: ****LangGraph**** RAG Engine ****&**** SSE Streaming**

**Target Files:** backend/app/rag/graph.py, backend/app/rag/nodes/, backend/app/api/v1/endpoints/chat.py

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **LangGraph**** Workflow ****&**** State Machine (state.py, graph.py, conditional routing for single-project vs. cross-project comparison)** | **Claude (Free Web)** | Understands LangGraph StateGraph edges, conditional routing (enough_evidence yes/no), and multi-project query decomposition cleanly. |
| **Answer Generation ****&**** Citation Validation (answer_generation.py, citation_validation.py, ****FastAPI**** SSE ****StreamingResponse****)** | **Google Antigravity** | Connects Ollama's streaming API to FastAPI SSE events while validating that every returned citation maps to a real retrieved chunk_id and page_number. |
| **Local Runtime Chat LLM (Runs inside your app for free)** | **Ollama**** (qwen2.5:7b or llama3.1:8b)** | Best open-weights local models for strict RAG grounding and structured JSON citation output. *(Free cloud backup: ****Groq****** Free API****).* |

**Phase 6: Automated Testing, Hardening ****&**** Free Deployment**

**Target Files:** backend/tests/unit/, backend/tests/integration/, backend/tests/evaluation/, docker-compose.yml

| **Sub-Task / Component** | **Best Free AI Tool ****&**** Model** | **Why It Builds This Best** |
| --- | --- | --- |
| **Unit ****&**** Security Tests (Testing validator.py, chunker.py, security.py, corrupt files, prompt injections)** | **Qodo**** (VS Code Extension — Free)** | Built specifically to analyze Python functions and auto-generate pytest suites covering edge cases and failure modes. |
| **RAG Evaluation ****&**** Citation Tests (tests/evaluation/ verifying retrieval recall and hallucination prevention)** | **Qodo** + **Gemini 2.5 Flash (AI Studio Free)** | Qodo generates the pytest harness; Gemini generates synthetic Q&A test pairs from sample documents to benchmark retrieval accuracy. |
| **Docker ****&**** Free Cloud Deployment (docker-****compose.yml****, ****Vercel**** UI + Hugging Face Spaces API + Cloudflare Tunnel)** | **Google Antigravity** | Generates production multi-stage Dockerfiles and verifies container networking between FastAPI, the worker, and Supabase. |

**Quick Master Summary**

- **Database ****&**** Complex Logic (SQL, ****Chunker****, ****LangGraph****):** **Claude (Free)** / **DeepSeek R1 (OpenRouter Free)**

- **UI Screens ****&**** Components:** **v0.dev (Free)**

- **Multi-File Backend Coding ****&**** Wiring:** **Google Antigravity** (or **Kiro** / **VS Code + Cline**)

- **Fast Inline Edits ****&**** TypeScript Glue:** **VS Code + GitHub Copilot (Free)**

- **Automated ****pytest**** ****&**** Edge-Case Testing:** **Qodo**** (Free)**

- **Local AI Runtime:** **Ollama**** (nomic-embed-text + qwen2.5:7b)** + **FlashRank**
