'use client';

import ReactMarkdown from 'react-markdown';
import type { Components } from 'react-markdown';
import { AlertCircle, RefreshCw } from 'lucide-react';
import type { ChatMessage, FeedbackDetails, FeedbackValue } from '@/hooks/useChatStream';
import { BrandMark } from '@/components/layout/BrandMark';
import { CitationList } from '@/components/chat/CitationCard';
import { FeedbackControls } from '@/components/chat/FeedbackControls';
import { CodeBlock } from '@/components/chat/CodeBlock';
import { UserMessage } from '@/components/chat/UserMessage';

const markdownComponents: Components = {
  p: ({ children }) => <p className="leading-7">{children}</p>,
  ul: ({ children }) => <ul className="flex list-disc flex-col gap-1.5 pl-5 marker:text-muted-foreground">{children}</ul>,
  ol: ({ children }) => <ol className="flex list-decimal flex-col gap-1.5 pl-5 marker:text-muted-foreground">{children}</ol>,
  a: ({ children, href }) => (
    <a href={href} target="_blank" rel="noreferrer noopener" className="font-medium text-primary underline underline-offset-2">
      {children}
    </a>
  ),
  code: ({ children, className }) =>
    className ? (
      <code className={className}>{children}</code>
    ) : (
      <code className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[0.85em]">{children}</code>
    ),
  pre: ({ children }) => {
    const child = Array.isArray(children) ? children[0] : children;
    const className =
      child && typeof child === 'object' && 'props' in child
        ? (child.props as { className?: string }).className
        : undefined;
    const language = className?.replace('language-', '');
    return <CodeBlock language={language}>{children}</CodeBlock>;
  },
  blockquote: ({ children }) => (
    <blockquote className="border-l-2 border-primary/50 pl-4 text-muted-foreground">{children}</blockquote>
  ),
  h1: ({ children }) => <h3 className="text-lg font-semibold">{children}</h3>,
  h2: ({ children }) => <h3 className="text-base font-semibold">{children}</h3>,
  h3: ({ children }) => <h4 className="text-sm font-semibold">{children}</h4>,
  table: ({ children }) => (
    <div className="scrollbar-thin overflow-x-auto rounded-xl border border-border">
      <table className="w-full text-left text-sm">{children}</table>
    </div>
  ),
  th: ({ children }) => <th className="border-b border-border bg-muted px-3 py-2 font-medium">{children}</th>,
  td: ({ children }) => <td className="border-b border-border px-3 py-2 last:border-0">{children}</td>,
};

type ChatMessageItemProps = {
  message: ChatMessage;
  isStreaming: boolean;
  busy: boolean;
  canRegenerate: boolean;
  onFeedback: (messageId: number, value: FeedbackValue | undefined, details?: FeedbackDetails) => void;
  onRegenerate: (messageId: number) => void;
  onRetry: (messageId: number) => void;
  onSelectVersion: (messageId: number, index: number) => void;
  onEdit: (messageId: number, content: string) => void;
  onSelectBranch: (messageId: number, index: number) => void;
};

export function ChatMessageItem({
  message,
  isStreaming,
  busy,
  canRegenerate,
  onFeedback,
  onRegenerate,
  onRetry,
  onSelectVersion,
  onEdit,
  onSelectBranch,
}: ChatMessageItemProps) {
  if (message.role === 'user') {
    return (
      <UserMessage
        message={message}
        busy={busy}
        onEdit={(content) => onEdit(message.id, content)}
        onSelectBranch={(index) => onSelectBranch(message.id, index)}
      />
    );
  }

  const isPending = isStreaming && !message.content;

  return (
    <div className="flex gap-4">
      <BrandMark className="mt-0.5 h-8 w-8 rounded-full" />
      <div className="flex min-w-0 flex-1 flex-col gap-4">
        <span className="sr-only">CO.GPT said:</span>
        {isPending ? (
          <div className="flex items-center gap-2 py-1.5 text-sm text-muted-foreground" role="status">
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
        ) : message.error ? (
          <div className="flex flex-col items-start gap-2">
            <p
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-sm leading-relaxed text-destructive"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              {message.content}
            </p>
            {message.retryable && canRegenerate && (
              <button
                type="button"
                onClick={() => onRetry(message.id)}
                disabled={busy}
                className="flex items-center gap-2 rounded-lg border border-border px-3 py-1.5 text-sm font-medium hover:bg-muted disabled:opacity-40"
              >
                <RefreshCw className="h-4 w-4" />
                Retry
              </button>
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-4 text-[15px] text-foreground">
            <ReactMarkdown components={markdownComponents}>{message.content}</ReactMarkdown>
            {isStreaming && (
              <span className="-mt-3 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-foreground/70" aria-hidden="true" />
            )}
          </div>
        )}

        {message.citations && message.citations.length > 0 && <CitationList citations={message.citations} />}

        {message.content && !isStreaming && (
          <FeedbackControls
            key={message.versionIndex ?? 0}
            content={message.content}
            value={message.feedback}
            details={message.feedbackDetails}
            versionIndex={message.versionIndex ?? 0}
            versionCount={message.versions?.length ?? 0}
            disabled={busy}
            onChange={(value, details) => onFeedback(message.id, value, details)}
            onRegenerate={canRegenerate ? () => onRegenerate(message.id) : undefined}
            onSelectVersion={(index) => onSelectVersion(message.id, index)}
          />
        )}
      </div>
    </div>
  );
}
