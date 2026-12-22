BEGIN;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM public.document_versions
        GROUP BY document_id, version_number
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Duplicate document version numbers exist; resolve them before applying this migration';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM public.document_versions v
        LEFT JOIN public.documents d ON d.id = v.document_id
        WHERE v.document_id IS NULL OR d.id IS NULL OR d.project_id IS NULL
    ) THEN
        RAISE EXCEPTION
            'Document versions without a project association exist; resolve them before applying this migration';
    END IF;

    IF EXISTS (
        SELECT d.project_id, v.sha256_hash
        FROM public.document_versions v
        JOIN public.documents d ON d.id = v.document_id
        WHERE v.sha256_hash IS NOT NULL
        GROUP BY d.project_id, v.sha256_hash
        HAVING COUNT(*) > 1
    ) THEN
        RAISE EXCEPTION
            'Duplicate document hashes exist within a project; resolve them before applying this migration';
    END IF;
END;
$$;

ALTER TABLE public.documents
    ADD COLUMN last_version_number INTEGER NOT NULL DEFAULT 0,
    ADD CONSTRAINT documents_last_version_number_nonnegative
        CHECK (last_version_number >= 0);

UPDATE public.documents d
SET last_version_number = COALESCE(
    (
        SELECT MAX(v.version_number)
        FROM public.document_versions v
        WHERE v.document_id = d.id
    ),
    0
);

ALTER TABLE public.document_versions
    ADD COLUMN project_id UUID;

UPDATE public.document_versions v
SET project_id = d.project_id
FROM public.documents d
WHERE d.id = v.document_id;

ALTER TABLE public.document_versions
    ALTER COLUMN document_id SET NOT NULL,
    ALTER COLUMN project_id SET NOT NULL,
    ADD CONSTRAINT document_versions_project_id_fkey
        FOREIGN KEY (project_id) REFERENCES public.projects(id) ON DELETE CASCADE;

CREATE UNIQUE INDEX uq_document_versions_document_version_number
    ON public.document_versions (document_id, version_number);

CREATE UNIQUE INDEX uq_document_versions_project_sha256_hash
    ON public.document_versions (project_id, sha256_hash)
    WHERE sha256_hash IS NOT NULL;

CREATE FUNCTION public.allocate_document_version()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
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

CREATE FUNCTION public.guard_document_version_counter()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF current_user NOT IN ('postgres', 'service_role') THEN
        RAISE EXCEPTION 'Document version counters are server-managed'
            USING ERRCODE = '42501';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER document_versions_allocate_number
    BEFORE INSERT ON public.document_versions
    FOR EACH ROW
    EXECUTE FUNCTION public.allocate_document_version();

CREATE TRIGGER documents_guard_version_counter
    BEFORE UPDATE OF last_version_number ON public.documents
    FOR EACH ROW
    WHEN (NEW.last_version_number IS DISTINCT FROM OLD.last_version_number)
    EXECUTE FUNCTION public.guard_document_version_counter();

INSERT INTO storage.buckets (id, name, public)
VALUES ('documents', 'documents', FALSE)
ON CONFLICT (id) DO UPDATE SET public = FALSE;

COMMIT;
