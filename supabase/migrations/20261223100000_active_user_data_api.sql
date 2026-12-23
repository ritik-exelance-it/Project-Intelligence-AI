BEGIN;

CREATE SCHEMA IF NOT EXISTS private;
REVOKE ALL ON SCHEMA private FROM PUBLIC;
GRANT USAGE ON SCHEMA private TO authenticated;

CREATE OR REPLACE FUNCTION private.is_active_user()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.profiles
        WHERE id = auth.uid()
          AND is_active IS TRUE
    );
$$;

REVOKE ALL ON FUNCTION private.is_active_user() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.is_active_user() TO authenticated;

DROP POLICY IF EXISTS "All authenticated users can view profiles"
ON public.profiles;
CREATE POLICY "Active users can view their own profile"
ON public.profiles
FOR SELECT
TO authenticated
USING (id = (SELECT auth.uid()) AND private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access projects"
ON public.projects;
CREATE POLICY "Active users can view all projects"
ON public.projects
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access documents"
ON public.documents;
CREATE POLICY "Active users can view all documents"
ON public.documents
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access document_versions"
ON public.document_versions;
CREATE POLICY "Active users can view all document versions"
ON public.document_versions
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access validation_reports"
ON public.validation_reports;
CREATE POLICY "Active users can view all validation reports"
ON public.validation_reports
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access validation_checks"
ON public.validation_checks;
CREATE POLICY "Active users can view all validation checks"
ON public.validation_checks
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access document_approvals"
ON public.document_approvals;
CREATE POLICY "Active users can view all document approvals"
ON public.document_approvals
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access document_chunks"
ON public.document_chunks;
CREATE POLICY "Active users can view all document chunks"
ON public.document_chunks
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "All authenticated users can access ingestion_jobs"
ON public.ingestion_jobs;
CREATE POLICY "Active users can view all ingestion jobs"
ON public.ingestion_jobs
FOR SELECT
TO authenticated
USING (private.is_active_user());

DROP POLICY IF EXISTS "Users can access their own conversations"
ON public.conversations;
CREATE POLICY "Active users can access their own conversations"
ON public.conversations
FOR ALL
TO authenticated
USING (user_id = (SELECT auth.uid()) AND private.is_active_user())
WITH CHECK (user_id = (SELECT auth.uid()) AND private.is_active_user());

DROP POLICY IF EXISTS "Users can access messages in their conversations"
ON public.messages;
CREATE POLICY "Active users can access messages in their conversations"
ON public.messages
FOR ALL
TO authenticated
USING (
    private.is_active_user()
    AND EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
)
WITH CHECK (
    private.is_active_user()
    AND EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
);

DROP POLICY IF EXISTS "Users can access feedback in their conversations"
ON public.message_feedback;
CREATE POLICY "Active users can access feedback in their conversations"
ON public.message_feedback
FOR ALL
TO authenticated
USING (
    private.is_active_user()
    AND user_id = (SELECT auth.uid())
    AND EXISTS (
        SELECT 1
        FROM public.messages AS message
        JOIN public.conversations AS conversation
          ON conversation.id = message.conversation_id
        WHERE message.id = message_feedback.message_id
          AND conversation.user_id = (SELECT auth.uid())
    )
)
WITH CHECK (
    private.is_active_user()
    AND user_id = (SELECT auth.uid())
    AND EXISTS (
        SELECT 1
        FROM public.messages AS message
        JOIN public.conversations AS conversation
          ON conversation.id = message.conversation_id
        WHERE message.id = message_feedback.message_id
          AND conversation.user_id = (SELECT auth.uid())
    )
);

REVOKE ALL PRIVILEGES ON TABLE
    public.profiles,
    public.projects,
    public.documents,
    public.document_versions,
    public.validation_reports,
    public.validation_checks,
    public.document_approvals,
    public.document_chunks,
    public.ingestion_jobs,
    public.conversations,
    public.messages,
    public.message_feedback
FROM anon, authenticated;

GRANT SELECT ON TABLE
    public.profiles,
    public.projects,
    public.documents,
    public.document_versions,
    public.validation_reports,
    public.validation_checks,
    public.document_approvals,
    public.document_chunks,
    public.ingestion_jobs
TO authenticated;

COMMIT;
