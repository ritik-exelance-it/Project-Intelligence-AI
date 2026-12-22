DROP POLICY IF EXISTS "All authenticated users can access conversations"
ON public.conversations;
DROP POLICY IF EXISTS "All authenticated users can access messages"
ON public.messages;
DROP POLICY IF EXISTS "All authenticated users can access message_feedback"
ON public.message_feedback;
DROP POLICY IF EXISTS "Users can update their own profile"
ON public.profiles;

CREATE POLICY "Users can access their own conversations"
ON public.conversations
FOR ALL
TO authenticated
USING (user_id = (SELECT auth.uid()))
WITH CHECK (user_id = (SELECT auth.uid()));

CREATE POLICY "Users can access messages in their conversations"
ON public.messages
FOR ALL
TO authenticated
USING (
    EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
)
WITH CHECK (
    EXISTS (
        SELECT 1
        FROM public.conversations AS conversation
        WHERE conversation.id = messages.conversation_id
          AND conversation.user_id = (SELECT auth.uid())
    )
);

CREATE POLICY "Users can access feedback in their conversations"
ON public.message_feedback
FOR ALL
TO authenticated
USING (
    user_id = (SELECT auth.uid())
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
    user_id = (SELECT auth.uid())
    AND EXISTS (
        SELECT 1
        FROM public.messages AS message
        JOIN public.conversations AS conversation
          ON conversation.id = message.conversation_id
        WHERE message.id = message_feedback.message_id
          AND conversation.user_id = (SELECT auth.uid())
    )
);

REVOKE ALL PRIVILEGES
ON TABLE public.conversations, public.messages, public.message_feedback
FROM anon, authenticated;

REVOKE UPDATE
ON TABLE public.profiles
FROM anon, authenticated;
