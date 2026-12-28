'use client';

import { useCallback } from 'react';
import useSWR from 'swr';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import type { Project } from '@/types/project';

export type ConversationSummary = { id: string; title: string; created_at?: string };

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
  const { data, error, isLoading, mutate } = useSWR<ConversationSummary[]>('chat:conversations', () =>
    withSession(
      async () =>
        (await apiClient.get<ConversationSummary[]>('/api/v1/chat/conversations')) ?? [],
      [],
    ),
  );

  const renameConversation = useCallback(
    async (id: string, title: string) => {
      const trimmed = title.trim();
      if (!trimmed) return;
      await mutate(
        async (current) => {
          await withSession(
            () => apiClient.patch(`/api/v1/chat/conversations/${encodeURIComponent(id)}`, { title: trimmed }),
            undefined,
          );
          return (current ?? []).map((item) => (item.id === id ? { ...item, title: trimmed } : item));
        },
        {
          optimisticData: (current) =>
            (current ?? []).map((item) => (item.id === id ? { ...item, title: trimmed } : item)),
          rollbackOnError: true,
          revalidate: false,
        },
      );
    },
    [mutate],
  );

  const deleteConversation = useCallback(
    async (id: string) => {
      await mutate(
        async (current) => {
          await withSession(
            () => apiClient.delete(`/api/v1/chat/conversations/${encodeURIComponent(id)}`),
            undefined,
          );
          return (current ?? []).filter((item) => item.id !== id);
        },
        {
          optimisticData: (current) => (current ?? []).filter((item) => item.id !== id),
          rollbackOnError: true,
          revalidate: false,
        },
      );
    },
    [mutate],
  );

  return { conversations: data ?? [], error, isLoading, renameConversation, deleteConversation };
}
