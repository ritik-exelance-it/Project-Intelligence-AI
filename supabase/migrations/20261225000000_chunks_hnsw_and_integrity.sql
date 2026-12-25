BEGIN;

CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding_hnsw
ON public.document_chunks USING hnsw (embedding vector_cosine_ops);

DROP TRIGGER IF EXISTS document_chunks_content_tsv_update ON public.document_chunks;
DROP FUNCTION IF EXISTS public.document_chunks_content_tsv_trigger();
DROP INDEX IF EXISTS public.idx_document_chunks_fts;

ALTER TABLE public.document_chunks DROP COLUMN IF EXISTS content_tsv;
ALTER TABLE public.document_chunks
ADD COLUMN content_tsv tsvector
GENERATED ALWAYS AS (
    setweight(to_tsvector('english'::regconfig, coalesce(heading_path, '')), 'A') ||
    setweight(to_tsvector('english'::regconfig, content), 'B')
) STORED;

CREATE INDEX idx_document_chunks_fts
ON public.document_chunks USING gin (content_tsv);

ALTER TABLE public.document_chunks
    ALTER COLUMN document_version_id SET NOT NULL,
    ALTER COLUMN project_id SET NOT NULL,
    ADD CONSTRAINT uq_chunks_version_index UNIQUE (document_version_id, chunk_index);

ALTER TABLE public.document_versions
    ADD CONSTRAINT uq_versions_id_project UNIQUE (id, project_id),
    ADD CONSTRAINT uq_versions_id_document UNIQUE (id, document_id);

ALTER TABLE public.document_chunks
    ADD CONSTRAINT fk_chunks_version_project
    FOREIGN KEY (document_version_id, project_id)
    REFERENCES public.document_versions (id, project_id)
    ON DELETE CASCADE;

ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS fk_current_version,
    ADD CONSTRAINT fk_current_version
    FOREIGN KEY (current_version_id, id)
    REFERENCES public.document_versions (id, document_id);

ALTER TABLE public.messages
    ADD CONSTRAINT messages_role_check
    CHECK (role IN ('user', 'assistant', 'system'));

ALTER TABLE public.conversations
    ADD CONSTRAINT conversations_scope_check
    CHECK (scope IN ('single_project', 'compare_projects', 'all_projects'));

ALTER TABLE public.message_feedback
    ADD CONSTRAINT uq_feedback_message_user UNIQUE (message_id, user_id);

COMMIT;
