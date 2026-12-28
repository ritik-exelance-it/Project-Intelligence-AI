'use client';

import { useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowUp, Paperclip, Square } from 'lucide-react';

type ChatComposerProps = {
  isStreaming: boolean;
  scopeLabel: string;
  onSubmit: (value: string) => void;
  onStop: () => void;
};

export function ChatComposer({ isStreaming, scopeLabel, onSubmit, onStop }: ChatComposerProps) {
  const [value, setValue] = useState('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const router = useRouter();

  const resize = (element: HTMLTextAreaElement) => {
    element.style.height = 'auto';
    element.style.height = `${Math.min(element.scrollHeight, 200)}px`;
  };

  const submit = () => {
    const content = value.trim();
    if (!content || isStreaming) return;
    onSubmit(content);
    setValue('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
  };

  return (
    <div className="shrink-0 bg-background px-4 pb-4 pt-2 md:px-6">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
        className="mx-auto flex max-w-3xl flex-col gap-2"
      >
        <div className="flex items-end gap-2 rounded-2xl border border-input bg-card p-2 shadow-sm transition-colors focus-within:border-primary/60 focus-within:ring-2 focus-within:ring-ring/20">
          <button
            type="button"
            onClick={() => router.push('/documents')}
            aria-label="Upload documents"
            title="Upload documents"
            className="rounded-lg p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
          >
            <Paperclip className="h-5 w-5" />
          </button>
          <label htmlFor="chat-input" className="sr-only">
            Ask CO.GPT a question
          </label>
          <textarea
            id="chat-input"
            ref={textareaRef}
            value={value}
            rows={1}
            onChange={(event) => {
              setValue(event.target.value);
              resize(event.target);
            }}
            onKeyDown={(event) => {
              if (event.nativeEvent.isComposing || event.keyCode === 229) return;
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                submit();
              }
            }}
            placeholder={`Ask about ${scopeLabel.toLowerCase() === 'all projects' ? 'any project' : scopeLabel}...`}
            className="max-h-52 flex-1 resize-none bg-transparent px-1 py-2 text-sm leading-relaxed outline-none placeholder:text-muted-foreground"
          />
          {isStreaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Stop generating"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-foreground text-background transition-opacity hover:opacity-90"
            >
              <Square className="h-3.5 w-3.5" fill="currentColor" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!value.trim()}
              aria-label="Send message"
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground transition-colors hover:bg-primary/90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          )}
        </div>
        <p className="text-center text-xs text-muted-foreground">
          Searching <span className="font-medium text-foreground">{scopeLabel}</span>. Verify important answers
          against the cited sources.
        </p>
      </form>
    </div>
  );
}
