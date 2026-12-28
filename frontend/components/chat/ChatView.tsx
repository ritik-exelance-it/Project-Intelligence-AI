'use client';

import { useEffect, useRef } from 'react';
import { useChatStream } from '@/hooks/useChatStream';
import type { ChatMessage } from '@/hooks/useChatStream';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { useProjects } from '@/hooks/useWorkspaceData';
import { ChatEmptyState } from '@/components/chat/ChatEmptyState';
import { ChatMessageItem } from '@/components/chat/ChatMessageItem';
import { ChatComposer } from '@/components/chat/ChatComposer';

export function ChatView({ initialMessages }: { initialMessages?: ChatMessage[] }) {
  const { messages, setMessages, isStreaming, sendMessage, setFeedback, stop } = useChatStream();
  const { selectedProjectId } = useWorkspace();
  const { projects } = useProjects();
  const scrollRef = useRef<HTMLDivElement>(null);

  const scopeLabel = projects.find((project) => project.id === selectedProjectId)?.name ?? 'All projects';

  useEffect(() => {
    if (initialMessages) setMessages(initialMessages);
  }, [initialMessages, setMessages]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollTo({ top: element.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  const handleSend = (content: string) => {
    void sendMessage(content, selectedProjectId || undefined);
  };

  return (
    <div className="flex h-full flex-col">
      <div ref={scrollRef} className="flex-1 overflow-y-auto">
        {messages.length === 0 ? (
          <ChatEmptyState scopeLabel={scopeLabel} onSelectPrompt={handleSend} />
        ) : (
          <ol aria-label="Conversation" className="mx-auto flex max-w-3xl flex-col gap-8 px-4 py-8 md:px-6">
            {messages.map((message, index) => (
              <li key={message.id}>
                <ChatMessageItem
                  message={message}
                  isStreaming={isStreaming && index === messages.length - 1}
                  onFeedback={setFeedback}
                />
              </li>
            ))}
          </ol>
        )}
      </div>
      <ChatComposer isStreaming={isStreaming} scopeLabel={scopeLabel} onSubmit={handleSend} onStop={stop} />
    </div>
  );
}
