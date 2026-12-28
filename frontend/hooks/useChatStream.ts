'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { apiClient } from '@/lib/api-client';
import { createClient } from '@/lib/supabase/client';
import type { ConversationSummary } from '@/hooks/useWorkspaceData';

export type ChatCitation = {
  title: string;
  page?: number;
  section?: string;
  snippet?: string;
  project_name?: string;
  document_id?: string;
};

export type FeedbackValue = 'up' | 'down';

export type FeedbackDetails = {
  reason?: string;
  comment?: string;
};

export type ChatTool = 'web_search' | 'deep_research';

export type AssistantVersion = {
  content: string;
  citations?: ChatCitation[];
  feedback?: FeedbackValue;
  feedbackDetails?: FeedbackDetails;
};

export type PromptBranch = {
  content: string;
  tail: ChatMessage[];
};

export type ChatMessage = {
  id: number;
  serverId?: string;
  role: 'user' | 'assistant';
  content: string;
  citations?: ChatCitation[];
  feedback?: FeedbackValue;
  feedbackDetails?: FeedbackDetails;
  error?: boolean;
  retryable?: boolean;
  /** Assistant only: every generated answer for this turn. */
  versions?: AssistantVersion[];
  versionIndex?: number;
  /** User only: each edited prompt along with the conversation that followed it. */
  branches?: PromptBranch[];
  branchIndex?: number;
};

export type StoredChatMessage = {
  id: string;
  conversation_id: string;
  role: string;
  content: string;
  citations?: ChatCitation[] | null;
  metadata?: Record<string, unknown> | null;
  created_at?: string;
};

export type ConversationMessagesPage = {
  messages: StoredChatMessage[];
  has_more: boolean;
  next_cursor: string | null;
  project_id?: string | null;
};

type StreamOptions = { projectId?: string; tools?: ChatTool[] };

type StreamTarget = {
  userId?: number;
  regenerateMessageId?: string;
  editMessageId?: string;
};

type UseChatStreamOptions = {
  onConversationCreated?: (conversation: ConversationSummary) => void;
};

const MAX_TITLE_LENGTH = 80;

function buildConversationTitle(prompt: string): string {
  const collapsed = prompt.replace(/\s+/g, ' ').trim();
  if (collapsed.length <= MAX_TITLE_LENGTH) return collapsed;
  return `${collapsed.slice(0, MAX_TITLE_LENGTH - 3).trimEnd()}...`;
}

type ParsedEvent = {
  chunk?: string;
  citations?: ChatCitation[];
  user_message_id?: string;
  assistant_message_id?: string;
} | null;

function parseSseEvent(event: string): ParsedEvent {
  const data = event
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => (line.startsWith('data: ') ? line.slice(6) : line.slice(5)))
    .join('\n');
  if (!data || data === '[DONE]') return null;

  try {
    const parsed = JSON.parse(data) as {
      chunk?: unknown;
      citations?: ChatCitation[];
      user_message_id?: unknown;
      assistant_message_id?: unknown;
    };
    const result: NonNullable<ParsedEvent> = {};
    if (typeof parsed.chunk === 'string') result.chunk = parsed.chunk;
    if (Array.isArray(parsed.citations)) result.citations = parsed.citations;
    if (typeof parsed.user_message_id === 'string') result.user_message_id = parsed.user_message_id;
    if (typeof parsed.assistant_message_id === 'string') {
      result.assistant_message_id = parsed.assistant_message_id;
    }
    if (
      result.chunk === undefined &&
      result.citations === undefined &&
      result.user_message_id === undefined &&
      result.assistant_message_id === undefined
    ) {
      result.chunk = data;
    }
    return result;
  } catch {
    return { chunk: data };
  }
}

function mapStoredMessages(stored: StoredChatMessage[], allocateId: () => number): ChatMessage[] {
  return stored
    .filter((item): item is StoredChatMessage & { role: 'user' | 'assistant' } =>
      item.role === 'user' || item.role === 'assistant',
    )
    .map((item) => {
      const message: ChatMessage = {
        id: allocateId(),
        serverId: item.id,
        role: item.role,
        content: item.content,
      };
      if (Array.isArray(item.citations) && item.citations.length > 0) {
        message.citations = item.citations;
      }
      if (item.role === 'assistant' && !item.content) {
        message.content = 'The response was stopped before any text arrived.';
        message.error = true;
        message.retryable = true;
      }
      return message;
    });
}

function snapshotVersion(message: ChatMessage): AssistantVersion {
  return {
    content: message.content,
    citations: message.citations,
    feedback: message.feedback,
    feedbackDetails: message.feedbackDetails,
  };
}

function withSavedVersion(message: ChatMessage): ChatMessage {
  const versions = [...(message.versions ?? [])];
  versions[message.versionIndex ?? 0] = snapshotVersion(message);
  return { ...message, versions, versionIndex: message.versionIndex ?? 0 };
}

export function useChatStream({ onConversationCreated }: UseChatStreamOptions = {}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [hasMoreMessages, setHasMoreMessages] = useState(false);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const nextIdRef = useRef(1);
  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesRef = useRef<ChatMessage[]>([]);
  const sendLockRef = useRef(false);
  const conversationIdRef = useRef<string | null>(null);
  const onConversationCreatedRef = useRef(onConversationCreated);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    onConversationCreatedRef.current = onConversationCreated;
  }, [onConversationCreated]);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const getConversationId = useCallback(() => conversationIdRef.current, []);

  const abortActiveStream = useCallback(() => {
    const active = abortControllerRef.current;
    abortControllerRef.current = null;
    active?.abort();
    sendLockRef.current = false;
    setIsStreaming(false);
  }, []);

  const loadMessages = useCallback(
    (
      conversationId: string,
      stored: StoredChatMessage[],
      pageInfo?: Pick<ConversationMessagesPage, 'has_more' | 'next_cursor'>,
    ) => {
      abortActiveStream();
      conversationIdRef.current = conversationId;
      setActiveConversationId(conversationId);
      nextIdRef.current = 1;
      setMessages(mapStoredMessages(stored, () => nextIdRef.current++));
      setHasMoreMessages(Boolean(pageInfo?.has_more));
      setNextCursor(pageInfo?.next_cursor ?? null);
    },
    [abortActiveStream],
  );

  const prependMessages = useCallback(
    (
      conversationId: string,
      stored: StoredChatMessage[],
      pageInfo: Pick<ConversationMessagesPage, 'has_more' | 'next_cursor'>,
    ) => {
      if (conversationIdRef.current !== conversationId) return;
      const older = mapStoredMessages(stored, () => nextIdRef.current++);
      setMessages((current) => [...older, ...current]);
      setHasMoreMessages(pageInfo.has_more);
      setNextCursor(pageInfo.next_cursor ?? null);
    },
    [],
  );

  const clearChat = useCallback(() => {
    abortActiveStream();
    conversationIdRef.current = null;
    setActiveConversationId(null);
    setHasMoreMessages(false);
    setNextCursor(null);
    nextIdRef.current = 1;
    setMessages([]);
  }, [abortActiveStream]);

  const updateMessage = useCallback((id: number, update: (message: ChatMessage) => ChatMessage) => {
    setMessages((current) => current.map((message) => (message.id === id ? update(message) : message)));
  }, []);

  const getAccessToken = useCallback(async () => {
    const supabase = createClient();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (session?.access_token) apiClient.setAuthToken(session.access_token);
    return session?.access_token ?? null;
  }, []);

  const streamInto = useCallback(
    async (assistantId: number, prompt: string, options: StreamOptions, target: StreamTarget = {}) => {
      setIsStreaming(true);
      const token = await getAccessToken();
      if (!token) {
        updateMessage(assistantId, (message) => ({
          ...message,
          content: 'Your login session has expired. Please sign in again.',
          error: true,
        }));
        sendLockRef.current = false;
        setIsStreaming(false);
        return;
      }

      const controller = new AbortController();
      abortControllerRef.current = controller;
      const isCurrent = () => abortControllerRef.current === controller;
      let receivedText = false;

      const apply = (parsed: ParsedEvent) => {
        if (!parsed || !isCurrent()) return;
        if (parsed.user_message_id && target.userId !== undefined) {
          const serverId = parsed.user_message_id;
          updateMessage(target.userId, (message) => ({ ...message, serverId }));
        }
        if (parsed.assistant_message_id) {
          const serverId = parsed.assistant_message_id;
          updateMessage(assistantId, (message) => ({ ...message, serverId }));
        }
        if (parsed.chunk) receivedText = true;
        if (parsed.chunk || parsed.citations) {
          updateMessage(assistantId, (message) => ({
            ...message,
            content: parsed.chunk ? `${message.content}${parsed.chunk}` : message.content,
            ...(parsed.citations ? { citations: parsed.citations } : {}),
          }));
        }
      };

      try {
        let activeConversationId = conversationIdRef.current;
        if (!activeConversationId) {
          const created = await apiClient.post<ConversationSummary>(
            '/api/v1/chat/conversations',
            {
              title: buildConversationTitle(prompt),
              ...(options.projectId ? { project_id: options.projectId } : {}),
            },
            { signal: controller.signal },
          );
          if (!isCurrent()) return;
          if (!created?.id) throw new Error('Failed to create conversation');
          activeConversationId = created.id;
          conversationIdRef.current = created.id;
          setActiveConversationId(created.id);
          onConversationCreatedRef.current?.(created);
        }

        const response = await fetch('/api/v1/chat/stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
          body: JSON.stringify({
            message: prompt,
            conversation_id: activeConversationId,
            ...(target.regenerateMessageId ? { regenerate_message_id: target.regenerateMessageId } : {}),
            ...(target.editMessageId ? { edit_message_id: target.editMessageId } : {}),
            ...(options.projectId ? { project_id: options.projectId } : {}),
            ...(options.tools?.length ? { tools: options.tools } : {}),
          }),
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`Chat request failed (${response.status})`);
        if (!response.body) throw new Error('The chat response did not include a readable stream');

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer = `${buffer}${decoder.decode(value, { stream: true })}`.replace(/\r\n/g, '\n');
          const events = buffer.split('\n\n');
          buffer = events.pop() || '';
          events.forEach((event) => apply(parseSseEvent(event)));
        }

        buffer = `${buffer}${decoder.decode()}`.replace(/\r\n/g, '\n');
        if (buffer.trim()) buffer.split('\n\n').forEach((event) => apply(parseSseEvent(event)));
      } catch (error) {
        if (!isCurrent()) return;
        if (controller.signal.aborted || (error instanceof DOMException && error.name === 'AbortError')) {
          if (!receivedText) {
            updateMessage(assistantId, (message) => ({
              ...message,
              content: 'The response was stopped before any text arrived.',
              error: true,
              retryable: true,
            }));
          }
        } else {
          const detail = error instanceof Error ? error.message : 'Chat request failed';
          updateMessage(assistantId, (message) => ({ ...message, content: detail, error: true }));
        }
      } finally {
        if (isCurrent()) {
          abortControllerRef.current = null;
          sendLockRef.current = false;
          setIsStreaming(false);
        }
      }
    },
    [getAccessToken, updateMessage],
  );

  const sendMessage = useCallback(
    async (input: string, options: StreamOptions = {}) => {
      const content = input.trim();
      if (!content || isStreaming || sendLockRef.current) return;
      sendLockRef.current = true;

      const userId = nextIdRef.current++;
      const assistantId = nextIdRef.current++;
      setMessages((current) => [
        ...current,
        { id: userId, role: 'user', content },
        { id: assistantId, role: 'assistant', content: '' },
      ]);
      await streamInto(assistantId, content, options, { userId });
    },
    [isStreaming, streamInto],
  );

  /** Replaces an assistant turn in place without inserting the user message again. */
  const regenerate = useCallback(
    async (assistantId: number, options: StreamOptions = {}) => {
      if (isStreaming || sendLockRef.current) return;
      const current = messagesRef.current;
      const index = current.findIndex((message) => message.id === assistantId);
      const targetAssistant = current[index];
      const prompt = current[index - 1];
      if (index < 1 || !targetAssistant || prompt?.role !== 'user') return;
      sendLockRef.current = true;

      setMessages((list) =>
        list.slice(0, index + 1).map((message) => {
          if (message.id !== assistantId) return message;
          return {
            ...message,
            content: '',
            citations: undefined,
            feedback: undefined,
            feedbackDetails: undefined,
            error: false,
            retryable: false,
            versions: undefined,
            versionIndex: undefined,
          };
        }),
      );
      await streamInto(assistantId, prompt.content, options, {
        userId: prompt.id,
        regenerateMessageId: targetAssistant.serverId,
      });
    },
    [isStreaming, streamInto],
  );

  const selectVersion = useCallback(
    (assistantId: number, versionIndex: number) => {
      if (isStreaming) return;
      updateMessage(assistantId, (message) => {
        const saved = withSavedVersion(message);
        const target = saved.versions?.[versionIndex];
        if (!target) return saved;
        return { ...saved, ...target, error: false, versionIndex };
      });
    },
    [isStreaming, updateMessage],
  );

  /** Updates a user prompt in place and replaces everything after it with a new reply. */
  const editMessage = useCallback(
    async (userMessageId: number, nextContent: string, options: StreamOptions = {}) => {
      const content = nextContent.trim();
      if (!content || isStreaming || sendLockRef.current) return;
      const current = messagesRef.current;
      const index = current.findIndex((message) => message.id === userMessageId);
      const original = current[index];
      if (index < 0 || original.role !== 'user' || original.content === content) return;
      sendLockRef.current = true;

      const assistantId = nextIdRef.current++;
      setMessages([
        ...current.slice(0, index),
        { ...original, content, branches: undefined, branchIndex: undefined },
        { id: assistantId, role: 'assistant', content: '' },
      ]);
      await streamInto(assistantId, content, options, {
        userId: original.id,
        editMessageId: original.serverId,
      });
    },
    [isStreaming, streamInto],
  );

  const selectBranch = useCallback(
    (userMessageId: number, branchIndex: number) => {
      if (isStreaming) return;
      setMessages((current) => {
        const index = current.findIndex((message) => message.id === userMessageId);
        const original = current[index];
        const target = original?.branches?.[branchIndex];
        if (!original?.branches || !target) return current;

        const branches = [...original.branches];
        branches[original.branchIndex ?? 0] = { content: original.content, tail: current.slice(index + 1) };
        return [
          ...current.slice(0, index),
          { ...original, content: target.content, branches, branchIndex },
          ...target.tail,
        ];
      });
    },
    [isStreaming],
  );

  const setFeedback = useCallback(
    (messageId: number, feedback: FeedbackValue | undefined, details?: FeedbackDetails) => {
      updateMessage(messageId, (message) =>
        withSavedVersion({ ...message, feedback, feedbackDetails: feedback ? details : undefined }),
      );
    },
    [updateMessage],
  );

  const stop = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  return {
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
    sendMessage,
    regenerate,
    selectVersion,
    editMessage,
    selectBranch,
    setFeedback,
    stop,
  };
}
