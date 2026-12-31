BEGIN;

ALTER TABLE public.document_chunks
    ADD COLUMN project_status VARCHAR(50),
    ADD COLUMN document_status VARCHAR(50),
    ADD COLUMN version_status VARCHAR(50),
    ADD COLUMN is_current BOOLEAN;

UPDATE public.document_chunks dc
SET
    project_status = p.status,
    document_status = d.status,
    version_status = dv.status,
    is_current = (dv.id = d.current_version_id)
FROM public.document_versions dv
INNER JOIN public.documents d ON dv.document_id = d.id
INNER JOIN public.projects p ON dv.project_id = p.id
WHERE dc.document_version_id = dv.id
  AND dc.project_id = dv.project_id;

ALTER TABLE public.document_chunks
    ALTER COLUMN project_status SET NOT NULL,
    ALTER COLUMN document_status SET NOT NULL,
    ALTER COLUMN version_status SET NOT NULL,
    ALTER COLUMN is_current SET NOT NULL;

CREATE FUNCTION public.sync_document_chunk_filter_columns()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    SELECT p.status, d.status, dv.status, (dv.id = d.current_version_id)
    INTO NEW.project_status, NEW.document_status,
         NEW.version_status, NEW.is_current
    FROM public.document_versions dv
    INNER JOIN public.documents d ON dv.document_id = d.id
    INNER JOIN public.projects p ON dv.project_id = p.id
    WHERE dv.id = NEW.document_version_id
      AND p.id = NEW.project_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trigger_sync_document_chunk_filter_columns
    BEFORE INSERT OR UPDATE OF document_version_id, project_id
    ON public.document_chunks
    FOR EACH ROW
    EXECUTE FUNCTION public.sync_document_chunk_filter_columns();

CREATE FUNCTION public.sync_project_status_to_chunks()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    UPDATE public.document_chunks
    SET project_status = NEW.status
    WHERE project_id = NEW.id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trigger_sync_project_status_to_chunks
    AFTER UPDATE OF status ON public.projects
    FOR EACH ROW
    EXECUTE FUNCTION public.sync_project_status_to_chunks();

CREATE FUNCTION public.sync_document_status_to_chunks()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    UPDATE public.document_chunks dc
    SET
        document_status = NEW.status,
        is_current = (dv.id = NEW.current_version_id)
    FROM public.document_versions dv
    WHERE dv.document_id = NEW.id
      AND dc.document_version_id = dv.id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trigger_sync_document_status_to_chunks
    AFTER UPDATE OF status, current_version_id ON public.documents
    FOR EACH ROW
    EXECUTE FUNCTION public.sync_document_status_to_chunks();

CREATE FUNCTION public.sync_version_status_to_chunks()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    UPDATE public.document_chunks dc
    SET
        version_status = NEW.status,
        document_status = d.status,
        project_status = p.status,
        is_current = (NEW.id = d.current_version_id)
    FROM public.documents d
    INNER JOIN public.projects p ON d.project_id = p.id
    WHERE dc.document_version_id = NEW.id
      AND d.id = NEW.document_id
      AND p.id = NEW.project_id;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trigger_sync_version_status_to_chunks
    AFTER UPDATE OF status, document_id, project_id
    ON public.document_versions
    FOR EACH ROW
    EXECUTE FUNCTION public.sync_version_status_to_chunks();

COMMIT;
