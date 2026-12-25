'use client';

import { useCallback, useState } from 'react';
import { apiClient } from '@/lib/api-client';
import { createClient } from '@/lib/supabase/client';

export type ChatCitation = {
  title: string;
  page?: number;
};

export type ChatMessage = {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  citations?: ChatCitation[];
  feedback?: 'up' | 'down';
};

export function useChatStream() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);

  const sendMessage = useCallback(async (input: string, projectId?: string) => {
    const content = input.trim();
    if (!content || isStreaming) return;

    const supabase = createClient();
    const { data: { session } } = await supabase.auth.getSession();
    if (!session?.access_token) {
      setMessages((current) => [
        ...current,
        { id: Date.now(), role: 'assistant', content: 'Your login session has expired. Please sign in again.' },
      ]);
      return;
    }

    apiClient.setAuthToken(session.access_token);
    const userId = Date.now();
    const assistantId = userId + 1;
    setMessages((current) => [
      ...current,
      { id: userId, role: 'user', content },
      { id: assistantId, role: 'assistant', content: '' },
    ]);
    setIsStreaming(true);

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
      });
      if (!response.ok) throw new Error(`Chat request failed (${response.status})`);
      if (!response.body) throw new Error('The chat response did not include a readable stream');

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() || '';

        for (const event of events) {
          const data = event
            .split('\n')
            .filter((line) => line.startsWith('data: '))
            .map((line) => line.slice(6))
            .join('\n');
          if (!data || data === '[DONE]') continue;

          let chunk = data;
          let citations: ChatCitation[] | undefined;
          try {
            const parsed = JSON.parse(data) as { chunk?: unknown; citations?: ChatCitation[] };
            if (typeof parsed.chunk === 'string') chunk = parsed.chunk;
            if (Array.isArray(parsed.citations)) citations = parsed.citations;
          } catch {
            chunk = data;
          }

          setMessages((current) =>
            current.map((message) =>
              message.id === assistantId
                ? {
                    ...message,
                    content: `${message.content}${chunk}`,
                    ...(citations ? { citations } : {}),
                  }
                : message
            )
          );
        }
      }
    } catch (error) {
      const detail = error instanceof Error ? error.message : 'Chat request failed';
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantId ? { ...message, content: detail } : message
        )
      );
    } finally {
      setIsStreaming(false);
    }
  }, [isStreaming]);

  const setFeedback = useCallback((messageId: number, feedback: 'up' | 'down') => {
    setMessages((current) =>
      current.map((message) =>
        message.id === messageId ? { ...message, feedback } : message
      )
    );
  }, []);

  return { messages, setMessages, isStreaming, sendMessage, setFeedback };
}
