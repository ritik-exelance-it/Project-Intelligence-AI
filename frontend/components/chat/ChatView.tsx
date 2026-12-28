'use client';

import { useEffect, useRef, useState } from 'react';
import { ArrowDown } from 'lucide-react';
import { useChatStream } from '@/hooks/useChatStream';
import type { ChatMessage, ChatTool } from '@/hooks/useChatStream';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { useProjects } from '@/hooks/useWorkspaceData';
import { ChatEmptyState } from '@/components/chat/ChatEmptyState';
import { ChatMessageItem } from '@/components/chat/ChatMessageItem';
import { ChatComposer } from '@/components/chat/ChatComposer';

export function ChatView({ initialMessages }: { initialMessages?: ChatMessage[] }) {
  const chat = useChatStream();
  const { messages, setMessages, isStreaming } = chat;
  const { selectedProjectId } = useWorkspace();
  const { projects } = useProjects();
  const [tools, setTools] = useState<ChatTool[]>([]);
  const [atBottom, setAtBottom] = useState(true);
  const scrollRef = useRef<HTMLDivElement>(null);

  const scopeLabel = projects.find((project) => project.id === selectedProjectId)?.name ?? 'All projects';
  const options = { projectId: selectedProjectId || undefined, tools };
  const lastAssistantId = [...messages].reverse().find((message) => message.role === 'assistant')?.id;

  useEffect(() => {
    if (initialMessages) setMessages(initialMessages);
  }, [initialMessages, setMessages]);

  useEffect(() => {
    const element = scrollRef.current;
    if (element && atBottom) element.scrollTo({ top: element.scrollHeight });
  }, [messages, atBottom]);

  const scrollToBottom = () => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  };

  const handleSend = (content: string) => {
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
        {messages.length === 0 ? (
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
        scopeLabel={scopeLabel}
        tools={tools}
        onToolsChange={setTools}
        onSubmit={handleSend}
        onStop={chat.stop}
      />
    </div>
  );
}
