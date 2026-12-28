'use client';

import { useCallback } from 'react';
import useSWR, { useSWRConfig } from 'swr';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import type { Project } from '@/types/project';

export type ConversationSummary = {
  id: string;
  title: string;
  project_id?: string | null;
  archived_at?: string | null;
  created_at?: string;
};

export type ConversationSearchResult = ConversationSummary & { snippet?: string | null };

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

export const CONVERSATIONS_KEY = 'chat:conversations';

export function useConversations() {
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR<ConversationSummary[]>(CONVERSATIONS_KEY, () =>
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

  const archiveConversation = useCallback(
    async (id: string) => {
      await mutate(
        async (current) => {
          await withSession(
            () => apiClient.patch(`/api/v1/chat/conversations/${encodeURIComponent(id)}`, { archived: true }),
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
      await globalMutate(ARCHIVED_KEY);
    },
    [mutate, globalMutate],
  );

  return {
    conversations: data ?? [],
    error,
    isLoading,
    renameConversation,
    deleteConversation,
    archiveConversation,
  };
}

const ARCHIVED_KEY = 'chat:conversations:archived';

export function useArchivedConversations(enabled: boolean) {
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR<ConversationSummary[]>(enabled ? ARCHIVED_KEY : null, () =>
    withSession(
      async () =>
        (await apiClient.get<ConversationSummary[]>('/api/v1/chat/conversations?archived=true')) ?? [],
      [],
    ),
  );

  const removeLocally = (id: string) => (current?: ConversationSummary[]) =>
    (current ?? []).filter((item) => item.id !== id);

  const unarchiveConversation = useCallback(
    async (id: string) => {
      await mutate(
        async (current) => {
          await withSession(
            () => apiClient.patch(`/api/v1/chat/conversations/${encodeURIComponent(id)}`, { archived: false }),
            undefined,
          );
          return removeLocally(id)(current);
        },
        { optimisticData: removeLocally(id), rollbackOnError: true, revalidate: false },
      );
      await globalMutate(CONVERSATIONS_KEY);
    },
    [mutate, globalMutate],
  );

  const deleteArchivedConversation = useCallback(
    async (id: string) => {
      await mutate(
        async (current) => {
          await withSession(
            () => apiClient.delete(`/api/v1/chat/conversations/${encodeURIComponent(id)}`),
            undefined,
          );
          return removeLocally(id)(current);
        },
        { optimisticData: removeLocally(id), rollbackOnError: true, revalidate: false },
      );
    },
    [mutate],
  );

  return { archived: data ?? [], error, isLoading, unarchiveConversation, deleteArchivedConversation };
}

export function useChatSearch(query: string) {
  const term = query.trim();
  const { data, error, isLoading } = useSWR<ConversationSearchResult[]>(
    term ? ['chat:search', term] : null,
    () =>
      withSession(
        async () =>
          (await apiClient.get<ConversationSearchResult[]>(
            `/api/v1/chat/conversations/search?q=${encodeURIComponent(term)}`,
          )) ?? [],
        [],
      ),
    { keepPreviousData: true, dedupingInterval: 5000 },
  );
  return { results: data, error, isLoading };
}
