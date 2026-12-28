'use client';

import useSWR from 'swr';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import type { Project } from '@/types/project';

export type ConversationSummary = { id: string; title: string };

async function withSession<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) return fallback;
  apiClient.setAuthToken(session.access_token);
  return load();
}

export function useProjects() {
  const { data, error, isLoading } = useSWR<Project[]>('projects:active', () =>
    withSession(() => projectsApi.list({ status: 'active' }), []),
  );
  return { projects: data ?? [], error, isLoading };
}

export function useConversations() {
  const { data, error, isLoading } = useSWR<ConversationSummary[]>('chat:conversations', () =>
    withSession(
      async () =>
        (await apiClient.get<ConversationSummary[]>('/api/v1/chat/conversations')) ?? [],
      [],
    ),
  );
  return { conversations: data ?? [], error, isLoading };
}
