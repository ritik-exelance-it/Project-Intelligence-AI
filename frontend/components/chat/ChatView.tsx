'use client';

import { AlertCircle, ArrowDown, Loader2 } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useSWRConfig } from 'swr';
import { useChatStream } from '@/hooks/useChatStream';
import type { ChatMessage, ConversationMessagesPage } from '@/hooks/useChatStream';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { CONVERSATIONS_KEY, useProjects } from '@/hooks/useWorkspaceData';
import type { ConversationSummary } from '@/hooks/useWorkspaceData';
import { apiClient } from '@/lib/api-client';
import { createClient } from '@/lib/supabase/client';
import { ChatEmptyState } from '@/components/chat/ChatEmptyState';
import { ChatMessageItem } from '@/components/chat/ChatMessageItem';
import { ChatComposer } from '@/components/chat/ChatComposer';

const MESSAGE_PAGE_SIZE = 50;

export function ChatView({
  conversationId = null,
  initialMessages,
}: {
  conversationId?: string | null;
  initialMessages?: ChatMessage[];
}) {
  const router = useRouter();
  const { mutate } = useSWRConfig();

  const handleConversationCreated = useCallback(
    (created: ConversationSummary) => {
      void mutate(
        CONVERSATIONS_KEY,
        (current: ConversationSummary[] | undefined) => {
          const list = current ?? [];
          return list.some((item) => item.id === created.id) ? list : [created, ...list];
        },
        { revalidate: false },
      );
      router.replace(`/chat?conversation=${encodeURIComponent(created.id)}`, { scroll: false });
    },
    [mutate, router],
  );

  const chat = useChatStream({ onConversationCreated: handleConversationCreated });
  const {
    messages,
    setMessages,
    isStreaming,
    activeConversationId,
    hasMoreMessages,
    nextCursor,
    getConversationId,
    loadMessages,
    prependMessages,
    clearChat,
  } = chat;
  const { selectedProjectId, setSelectedProjectId } = useWorkspace();
  const { projects } = useProjects();
  const [atBottom, setAtBottom] = useState(true);
  const [loadErrorState, setLoadErrorState] = useState<{ conversationId: string; message: string } | null>(null);
  const [olderLoadingFor, setOlderLoadingFor] = useState<string | null>(null);
  const [olderErrorState, setOlderErrorState] = useState<{ conversationId: string; message: string } | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const pendingScrollRestoreRef = useRef<{ height: number; top: number } | null>(null);
  const olderAbortRef = useRef<AbortController | null>(null);

  const loadingOlder = Boolean(conversationId) && olderLoadingFor === conversationId;
  const olderError =
    conversationId && olderErrorState?.conversationId === conversationId ? olderErrorState.message : null;

  const scopeLabel = projects.find((project) => project.id === selectedProjectId)?.name ?? 'All projects';
  const options = { projectId: selectedProjectId || undefined };
  const lastAssistantId = [...messages].reverse().find((message) => message.role === 'assistant')?.id;
  const loadError =
    conversationId && loadErrorState?.conversationId === conversationId ? loadErrorState.message : null;
  const loadingConversation = Boolean(conversationId) && activeConversationId !== conversationId && !loadError;

  useEffect(() => {
    if (initialMessages) setMessages(initialMessages);
  }, [initialMessages, setMessages]);

  useEffect(() => {
    olderAbortRef.current?.abort();
    olderAbortRef.current = null;
    pendingScrollRestoreRef.current = null;

    if (!conversationId) {
      if (getConversationId() !== null) clearChat();
      return;
    }

    if (conversationId === getConversationId()) return;

    const controller = new AbortController();
    let cancelled = false;

    clearChat();

    const load = async () => {
      try {
        const {
          data: { session },
        } = await createClient().auth.getSession();
        if (cancelled) return;
        if (!session?.access_token) {
          throw new Error('Your login session has expired. Please sign in again.');
        }
        apiClient.setAuthToken(session.access_token);
        const page = await apiClient.get<ConversationMessagesPage>(
          `/api/v1/chat/conversations/${encodeURIComponent(conversationId)}/messages?limit=${MESSAGE_PAGE_SIZE}`,
          { signal: controller.signal },
        );
        if (cancelled) return;
        setSelectedProjectId(page?.project_id ?? '');
        loadMessages(conversationId, page?.messages ?? [], page);
        setLoadErrorState(null);
        setOlderErrorState(null);
        setOlderLoadingFor(null);
        setAtBottom(true);
      } catch (error) {
        if (cancelled || controller.signal.aborted) return;
        setLoadErrorState({
          conversationId,
          message: error instanceof Error ? error.message : 'Could not load this conversation.',
        });
      }
    };

    void load();

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [conversationId, getConversationId, loadMessages, clearChat, setSelectedProjectId]);

  useLayoutEffect(() => {
    const restore = pendingScrollRestoreRef.current;
    const element = scrollRef.current;
    if (!restore || !element) return;
    element.scrollTop = restore.top + (element.scrollHeight - restore.height);
    pendingScrollRestoreRef.current = null;
  }, [messages]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && atBottom && !pendingScrollRestoreRef.current) {
      element.scrollTo({ top: element.scrollHeight });
    }
  }, [messages, atBottom]);

  const handleLoadOlder = async () => {
    if (!conversationId || !nextCursor || loadingOlder) return;
    const element = scrollRef.current;
    const controller = new AbortController();
    olderAbortRef.current?.abort();
    olderAbortRef.current = controller;
    setOlderLoadingFor(conversationId);
    setOlderErrorState(null);
    setAtBottom(false);

    try {
      const {
        data: { session },
      } = await createClient().auth.getSession();
      if (controller.signal.aborted) return;
      if (!session?.access_token) {
        throw new Error('Your login session has expired. Please sign in again.');
      }
      apiClient.setAuthToken(session.access_token);
      const page = await apiClient.get<ConversationMessagesPage>(
        `/api/v1/chat/conversations/${encodeURIComponent(conversationId)}/messages?limit=${MESSAGE_PAGE_SIZE}&before=${encodeURIComponent(nextCursor)}`,
        { signal: controller.signal },
      );
      if (controller.signal.aborted) return;
      if (element) {
        pendingScrollRestoreRef.current = { height: element.scrollHeight, top: element.scrollTop };
      }
      prependMessages(conversationId, page?.messages ?? [], {
        has_more: Boolean(page?.has_more),
        next_cursor: page?.next_cursor ?? null,
      });
    } catch (error) {
      if (controller.signal.aborted) return;
      setOlderErrorState({
        conversationId,
        message: error instanceof Error ? error.message : 'Could not load earlier messages.',
      });
    } finally {
      if (olderAbortRef.current === controller) {
        olderAbortRef.current = null;
        setOlderLoadingFor(null);
      }
    }
  };

  const scrollToBottom = () => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  };

  const handleSend = (content: string) => {
    setLoadErrorState(null);
    setAtBottom(true);
    void chat.sendMessage(content, options);
  };

  return (
    <div className="relative flex h-full flex-col">
      <div
        ref={scrollRef}
        onScroll={(event) => {
          const element = event.currentTarget;
          setAtBottom(element.scrollHeight - element.scrollTop - element.clientHeight < 80);
        }}
        className="scrollbar-thin flex-1 overflow-y-auto"
      >
        {loadingConversation ? (
          <div
            role="status"
            className="flex h-full items-center justify-center gap-2 px-4 text-sm text-muted-foreground"
          >
            <Loader2 className="h-4 w-4 animate-spin" />
            Loading conversation...
          </div>
        ) : loadError ? (
          <div className="mx-auto flex h-full max-w-3xl items-center justify-center px-4 py-8 md:px-6">
            <p
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm leading-relaxed text-destructive"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              {loadError}
            </p>
          </div>
        ) : messages.length === 0 ? (
          <ChatEmptyState scopeLabel={scopeLabel} onSelectPrompt={handleSend} />
        ) : (
          <ol aria-label="Conversation" className="mx-auto flex max-w-3xl flex-col gap-8 px-4 py-8 md:px-6">
            {hasMoreMessages && (
              <li className="flex flex-col items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleLoadOlder()}
                  disabled={loadingOlder || isStreaming}
                  className="flex items-center gap-2 rounded-full border border-border bg-background px-4 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
                >
                  {loadingOlder && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  {loadingOlder ? 'Loading earlier messages...' : 'Load earlier messages'}
                </button>
                {olderError && (
                  <p role="alert" className="text-xs text-destructive">
                    {olderError}
                  </p>
                )}
              </li>
            )}
            {messages.map((message, index) => (
              <li key={message.id} className="animate-message-in">
                <ChatMessageItem
                  message={message}
                  isStreaming={isStreaming && index === messages.length - 1}
                  busy={isStreaming}
                  canRegenerate={message.id === lastAssistantId}
                  onFeedback={chat.setFeedback}
                  onRegenerate={(id) => void chat.regenerate(id, options)}
                  onRetry={(id) => void chat.regenerate(id, options)}
                  onSelectVersion={chat.selectVersion}
                  onEdit={(id, content) => void chat.editMessage(id, content, options)}
                  onSelectBranch={chat.selectBranch}
                />
              </li>
            ))}
          </ol>
        )}
      </div>

      {!atBottom && messages.length > 0 && (
        <button
          type="button"
          onClick={scrollToBottom}
          aria-label="Scroll to latest message"
          className="absolute bottom-32 left-1/2 flex h-9 w-9 -translate-x-1/2 items-center justify-center rounded-full border border-border bg-background text-foreground shadow-md transition-colors hover:bg-muted"
        >
          <ArrowDown className="h-4 w-4" />
        </button>
      )}

      <ChatComposer
        isStreaming={isStreaming}
        disabled={loadingConversation}
        scopeLabel={scopeLabel}
        onSubmit={handleSend}
        onStop={chat.stop}
      />
    </div>
  );
}
