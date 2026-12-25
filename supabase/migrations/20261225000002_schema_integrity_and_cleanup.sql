BEGIN;

-- Allow deleting auth/profile users without failing on historical authorship references.
ALTER TABLE public.projects
    DROP CONSTRAINT IF EXISTS projects_created_by_fkey,
    ADD CONSTRAINT projects_created_by_fkey
    FOREIGN KEY (created_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS documents_uploaded_by_fkey,
    ADD CONSTRAINT documents_uploaded_by_fkey
    FOREIGN KEY (uploaded_by) REFERENCES public.profiles(id) ON DELETE SET NULL;

ALTER TABLE public.document_approvals
    DROP CONSTRAINT IF EXISTS document_approvals_reviewer_id_fkey,
    ADD CONSTRAINT document_approvals_reviewer_id_fkey
    FOREIGN KEY (reviewer_id) REFERENCES public.profiles(id) ON DELETE SET NULL;

-- Clear current_version_id if a single document_versions row is deleted (PostgreSQL 15+).
ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS fk_current_version,
    ADD CONSTRAINT fk_current_version
    FOREIGN KEY (current_version_id, id)
    REFERENCES public.document_versions (id, document_id)
    ON DELETE SET NULL (current_version_id);

-- Constrain lifecycle status values across core tables.
ALTER TABLE public.projects
    DROP CONSTRAINT IF EXISTS projects_status_check,
    ADD CONSTRAINT projects_status_check
    CHECK (status IN ('active', 'archived'));

ALTER TABLE public.documents
    DROP CONSTRAINT IF EXISTS documents_status_check,
    ADD CONSTRAINT documents_status_check
    CHECK (status IN (
        'uploaded',
        'validating',
        'pending_review',
        'review_required',
        'approved_pending_index',
        'indexing',
        'indexed',
        'rejected',
        'failed'
    ));

ALTER TABLE public.document_versions
    DROP CONSTRAINT IF EXISTS document_versions_status_check,
    ADD CONSTRAINT document_versions_status_check
    CHECK (status IN (
        'processing',
        'uploaded',
        'validating',
        'pending_review',
        'review_required',
        'approved_pending_index',
        'indexing',
        'indexed',
        'rejected',
        'failed'
    ));

ALTER TABLE public.validation_reports
    DROP CONSTRAINT IF EXISTS validation_reports_overall_status_check,
    ADD CONSTRAINT validation_reports_overall_status_check
    CHECK (overall_status IN ('passed', 'review_required', 'warning', 'failed'));

ALTER TABLE public.validation_reports
    DROP CONSTRAINT IF EXISTS validation_reports_risk_level_check,
    ADD CONSTRAINT validation_reports_risk_level_check
    CHECK (risk_level IS NULL OR risk_level IN ('low', 'medium', 'high', 'critical'));

ALTER TABLE public.ingestion_jobs
    DROP CONSTRAINT IF EXISTS ingestion_jobs_status_check,
    ADD CONSTRAINT ingestion_jobs_status_check
    CHECK (status IN ('pending', 'running', 'completed', 'failed', 'cancelled'));

-- Remove redundant indexes already covered by unique constraints/indexes.
DROP INDEX IF EXISTS public.idx_projects_slug;
DROP INDEX IF EXISTS public.idx_document_versions_document_id;

-- Harden trigger function search paths.
CREATE OR REPLACE FUNCTION public.allocate_document_version()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    allocated_project_id UUID;
    allocated_version_number INTEGER;
BEGIN
    UPDATE public.documents
    SET last_version_number = last_version_number + 1
    WHERE id = NEW.document_id
      AND project_id IS NOT NULL
    RETURNING project_id, last_version_number
    INTO allocated_project_id, allocated_version_number;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Document does not exist or is not associated with a project'
            USING ERRCODE = '23503';
    END IF;

    NEW.project_id := allocated_project_id;
    NEW.version_number := allocated_version_number;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.guard_document_version_counter()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF current_user NOT IN ('postgres', 'service_role') THEN
        RAISE EXCEPTION 'Document version counters are server-managed'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION public.update_updated_at_column()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at = pg_catalog.now();
    RETURN NEW;
END;
$$;

COMMIT;
