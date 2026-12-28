'use client';

import ReactMarkdown from 'react-markdown';
import type { Components } from 'react-markdown';
import type { ChatMessage, FeedbackDetails, FeedbackValue } from '@/hooks/useChatStream';
import { BrandMark } from '@/components/layout/BrandMark';
import { CitationList } from '@/components/chat/CitationCard';
import { FeedbackControls } from '@/components/chat/FeedbackControls';

const markdownComponents: Components = {
  p: ({ children }) => <p className="leading-relaxed">{children}</p>,
  ul: ({ children }) => <ul className="flex list-disc flex-col gap-1 pl-5">{children}</ul>,
  ol: ({ children }) => <ol className="flex list-decimal flex-col gap-1 pl-5">{children}</ol>,
  a: ({ children, href }) => (
    <a href={href} target="_blank" rel="noreferrer noopener" className="text-primary underline underline-offset-2">
      {children}
    </a>
  ),
  code: ({ children }) => (
    <code className="rounded bg-muted px-1 py-0.5 font-mono text-[0.85em]">{children}</code>
  ),
  pre: ({ children }) => (
    <pre className="overflow-x-auto rounded-lg bg-muted p-3 font-mono text-sm">{children}</pre>
  ),
  h1: ({ children }) => <h3 className="text-base font-semibold">{children}</h3>,
  h2: ({ children }) => <h3 className="text-base font-semibold">{children}</h3>,
  h3: ({ children }) => <h4 className="text-sm font-semibold">{children}</h4>,
};

type ChatMessageItemProps = {
  message: ChatMessage;
  isStreaming: boolean;
  onFeedback: (messageId: number, value: FeedbackValue | undefined, details?: FeedbackDetails) => void;
};

export function ChatMessageItem({ message, isStreaming, onFeedback }: ChatMessageItemProps) {
  if (message.role === 'user') {
    return (
      <div className="flex justify-end">
        <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm leading-relaxed text-primary-foreground">
          {message.content}
        </p>
      </div>
    );
  }

  const isPending = isStreaming && !message.content;

  return (
    <div className="flex gap-3">
      <BrandMark className="mt-0.5 h-7 w-7" />
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <span className="sr-only">CO.GPT said:</span>
        {isPending ? (
          <div className="flex items-center gap-2 py-1 text-sm text-muted-foreground" role="status">
            <span className="flex gap-1" aria-hidden="true">
              {[0, 150, 300].map((delay) => (
                <span
                  key={delay}
                  className="h-1.5 w-1.5 animate-bounce rounded-full bg-primary"
                  style={{ animationDelay: `${delay}ms` }}
                />
              ))}
            </span>
            Searching your documents
          </div>
        ) : (
          <div className="flex flex-col gap-3 text-sm text-foreground">
            <ReactMarkdown components={markdownComponents}>{message.content}</ReactMarkdown>
          </div>
        )}

        {message.citations && message.citations.length > 0 && (
          <CitationList citations={message.citations} />
        )}

        {message.content && !isStreaming && (
          <FeedbackControls
            content={message.content}
            value={message.feedback}
            details={message.feedbackDetails}
            onChange={(value, details) => onFeedback(message.id, value, details)}
          />
        )}
      </div>
    </div>
  );
}
