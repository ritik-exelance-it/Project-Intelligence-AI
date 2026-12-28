-- Archived conversations stay intact but are hidden from the main sidebar list.
ALTER TABLE public.conversations
    ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_conversations_user_archived_created
    ON public.conversations (user_id, archived_at, created_at DESC);
