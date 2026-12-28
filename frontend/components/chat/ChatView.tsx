'use client';

import { AlertCircle, ArrowDown, Loader2 } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useSWRConfig } from 'swr';
import { useChatStream } from '@/hooks/useChatStream';
import type { ChatMessage, StoredChatMessage } from '@/hooks/useChatStream';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { CONVERSATIONS_KEY, useProjects } from '@/hooks/useWorkspaceData';
import type { ConversationSummary } from '@/hooks/useWorkspaceData';
import { apiClient } from '@/lib/api-client';
import { createClient } from '@/lib/supabase/client';
import { ChatEmptyState } from '@/components/chat/ChatEmptyState';
import { ChatMessageItem } from '@/components/chat/ChatMessageItem';
import { ChatComposer } from '@/components/chat/ChatComposer';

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
  const { messages, setMessages, isStreaming, getConversationId, loadMessages, clearChat } = chat;
  const { selectedProjectId } = useWorkspace();
  const { projects } = useProjects();
  const [atBottom, setAtBottom] = useState(true);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [composerKey, setComposerKey] = useState(0);
  const scrollRef = useRef<HTMLDivElement>(null);

  const scopeLabel = projects.find((project) => project.id === selectedProjectId)?.name ?? 'All projects';
  const options = { projectId: selectedProjectId || undefined };
  const lastAssistantId = [...messages].reverse().find((message) => message.role === 'assistant')?.id;

  useEffect(() => {
    if (initialMessages) setMessages(initialMessages);
  }, [initialMessages, setMessages]);

  useEffect(() => {
    if (!conversationId) {
      if (getConversationId() !== null || loadError || loadingConversation) {
        clearChat();
        setLoadError(null);
        setLoadingConversation(false);
        setComposerKey((key) => key + 1);
      }
      return;
    }

    if (conversationId === getConversationId()) {
      setLoadError(null);
      setLoadingConversation(false);
      return;
    }

    const controller = new AbortController();
    let cancelled = false;

    clearChat();
    setLoadError(null);
    setLoadingConversation(true);
    setComposerKey((key) => key + 1);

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
        const data = await apiClient.get<StoredChatMessage[]>(
          `/api/v1/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
          { signal: controller.signal },
        );
        if (cancelled) return;
        loadMessages(conversationId, data ?? []);
        setAtBottom(true);
      } catch (error) {
        if (cancelled || controller.signal.aborted) return;
        setLoadError(error instanceof Error ? error.message : 'Could not load this conversation.');
      } finally {
        if (!cancelled) setLoadingConversation(false);
      }
    };

    void load();

    return () => {
      cancelled = true;
      controller.abort();
    };
    // loadError is intentionally omitted so clearing an error does not re-trigger loading.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId, getConversationId, loadMessages, clearChat]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && atBottom) element.scrollTo({ top: element.scrollHeight });
  }, [messages, atBottom]);

  const scrollToBottom = () => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  };

  const handleSend = (content: string) => {
    setLoadError(null);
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
        key={composerKey}
        isStreaming={isStreaming}
        scopeLabel={scopeLabel}
        onSubmit={handleSend}
        onStop={chat.stop}
      />
    </div>
  );
}
