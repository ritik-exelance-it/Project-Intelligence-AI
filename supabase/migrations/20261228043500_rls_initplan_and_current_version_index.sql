BEGIN;

-- Evaluate private.is_active_user() once per statement (InitPlan) instead of per row.
DROP POLICY IF EXISTS "Active users can view their own profile"
ON public.profiles;
CREATE POLICY "Active users can view their own profile"
ON public.profiles
FOR SELECT
TO authenticated
USING (id = (SELECT auth.uid()) AND (SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all projects"
ON public.projects;
CREATE POLICY "Active users can view all projects"
ON public.projects
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all documents"
ON public.documents;
CREATE POLICY "Active users can view all documents"
ON public.documents
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all document versions"
ON public.document_versions;
CREATE POLICY "Active users can view all document versions"
ON public.document_versions
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all validation reports"
ON public.validation_reports;
CREATE POLICY "Active users can view all validation reports"
ON public.validation_reports
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all validation checks"
ON public.validation_checks;
CREATE POLICY "Active users can view all validation checks"
ON public.validation_checks
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all document approvals"
ON public.document_approvals;
CREATE POLICY "Active users can view all document approvals"
ON public.document_approvals
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all document chunks"
ON public.document_chunks;
CREATE POLICY "Active users can view all document chunks"
ON public.document_chunks
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can view all ingestion jobs"
ON public.ingestion_jobs;
CREATE POLICY "Active users can view all ingestion jobs"
ON public.ingestion_jobs
FOR SELECT
TO authenticated
USING ((SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can access their own conversations"
ON public.conversations;
CREATE POLICY "Active users can access their own conversations"
ON public.conversations
FOR ALL
TO authenticated
USING (user_id = (SELECT auth.uid()) AND (SELECT private.is_active_user()))
WITH CHECK (user_id = (SELECT auth.uid()) AND (SELECT private.is_active_user()));

DROP POLICY IF EXISTS "Active users can access messages in their conversations"
ON public.messages;
CREATE POLICY "Active users can access messages in their conversations"
ON public.messages
FOR ALL
TO authenticated
USING (
    (SELECT private.is_active_user())
    AND EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
)
WITH CHECK (
    (SELECT private.is_active_user())
    AND EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
);

DROP POLICY IF EXISTS "Active users can access feedback in their conversations"
ON public.message_feedback;
CREATE POLICY "Active users can access feedback in their conversations"
ON public.message_feedback
FOR ALL
TO authenticated
USING (
    (SELECT private.is_active_user())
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
    (SELECT private.is_active_user())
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

-- Index documents.current_version_id (and id to cover the composite fk_current_version constraint).
CREATE INDEX IF NOT EXISTS idx_documents_current_version_id
ON public.documents (current_version_id, id);

COMMIT;
