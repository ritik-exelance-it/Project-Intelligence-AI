'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { apiClient } from '@/lib/api-client';
import { createClient } from '@/lib/supabase/client';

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

export type ChatMessage = {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  citations?: ChatCitation[];
  feedback?: FeedbackValue;
  feedbackDetails?: FeedbackDetails;
};

function parseSseEvent(event: string): { chunk?: string; citations?: ChatCitation[] } | null {
  const data = event
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => (line.startsWith('data: ') ? line.slice(6) : line.slice(5)))
    .join('\n');
  if (!data || data === '[DONE]') return null;

  try {
    const parsed = JSON.parse(data) as { chunk?: unknown; citations?: ChatCitation[] };
    const result: { chunk?: string; citations?: ChatCitation[] } = {};
    if (typeof parsed.chunk === 'string') result.chunk = parsed.chunk;
    if (Array.isArray(parsed.citations)) result.citations = parsed.citations;
    if (result.chunk === undefined && result.citations === undefined) {
      result.chunk = data;
    }
    return result;
  } catch {
    return { chunk: data };
  }
}

export function useChatStream() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const nextIdRef = useRef(1);
  const abortControllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  const sendMessage = useCallback(async (input: string, projectId?: string) => {
    const content = input.trim();
    if (!content || isStreaming) return;

    const supabase = createClient();
    const { data: { session } } = await supabase.auth.getSession();
    if (!session?.access_token) {
      const errorId = nextIdRef.current++;
      setMessages((current) => [
        ...current,
        { id: errorId, role: 'assistant', content: 'Your login session has expired. Please sign in again.' },
      ]);
      return;
    }

    apiClient.setAuthToken(session.access_token);
    const userId = nextIdRef.current++;
    const assistantId = nextIdRef.current++;
    setMessages((current) => [
      ...current,
      { id: userId, role: 'user', content },
      { id: assistantId, role: 'assistant', content: '' },
    ]);
    setIsStreaming(true);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    const applyParsedEvent = (parsed: { chunk?: string; citations?: ChatCitation[] } | null) => {
      if (!parsed) return;
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantId
            ? {
                ...message,
                content: parsed.chunk ? `${message.content}${parsed.chunk}` : message.content,
                ...(parsed.citations ? { citations: parsed.citations } : {}),
              }
            : message
        )
      );
    };

    try {
      const response = await fetch('/api/v1/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${session.access_token}`,
        },
        body: JSON.stringify({
          message: content,
          ...(projectId ? { project_id: projectId } : {}),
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

        for (const event of events) {
          applyParsedEvent(parseSseEvent(event));
        }
      }

      buffer = `${buffer}${decoder.decode()}`.replace(/\r\n/g, '\n');
      if (buffer.trim()) {
        for (const event of buffer.split('\n\n')) {
          applyParsedEvent(parseSseEvent(event));
        }
      }
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') {
        return;
      }
      const detail = error instanceof Error ? error.message : 'Chat request failed';
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantId ? { ...message, content: detail } : message
        )
      );
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
      setIsStreaming(false);
    }
  }, [isStreaming]);

  const setFeedback = useCallback(
    (messageId: number, feedback: FeedbackValue | undefined, details?: FeedbackDetails) => {
      setMessages((current) =>
        current.map((message) =>
          message.id === messageId
            ? { ...message, feedback, feedbackDetails: feedback ? details : undefined }
            : message
        )
      );
    },
    []
  );

  const stop = useCallback(() => {
    abortControllerRef.current?.abort();
  }, []);

  return { messages, setMessages, isStreaming, sendMessage, setFeedback, stop };
}
