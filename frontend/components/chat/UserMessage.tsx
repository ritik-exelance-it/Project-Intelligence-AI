'use client';

import { useEffect, useRef, useState } from 'react';
import { Check, Copy, Pencil } from 'lucide-react';
import type { ChatMessage } from '@/hooks/useChatStream';
import { useCopy } from '@/hooks/useCopy';
import { VersionPager } from '@/components/chat/VersionPager';
import { actionButton } from '@/components/chat/FeedbackControls';

type UserMessageProps = {
  message: ChatMessage;
  busy: boolean;
  onEdit: (content: string) => void;
  onSelectBranch: (index: number) => void;
};

export function UserMessage({ message, busy, onEdit, onSelectBranch }: UserMessageProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(message.content);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const { copied, copy } = useCopy();

  useEffect(() => {
    if (!editing) return;
    const element = textareaRef.current;
    if (!element) return;
    element.focus();
    element.setSelectionRange(element.value.length, element.value.length);
    element.style.height = `${Math.min(element.scrollHeight, 320)}px`;
  }, [editing]);

  if (editing) {
    return (
      <form
        className="ml-auto flex w-full max-w-[85%] flex-col gap-2 rounded-3xl bg-bubble p-3 text-bubble-foreground"
        onSubmit={(event) => {
          event.preventDefault();
          setEditing(false);
          onEdit(draft);
        }}
      >
        <label htmlFor={`edit-${message.id}`} className="sr-only">
          Edit message
        </label>
        <textarea
          id={`edit-${message.id}`}
          ref={textareaRef}
          value={draft}
          onChange={(event) => {
            setDraft(event.target.value);
            event.target.style.height = 'auto';
            event.target.style.height = `${Math.min(event.target.scrollHeight, 320)}px`;
          }}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setEditing(false);
          }}
          className="resize-none bg-transparent px-2 py-1 text-sm leading-relaxed outline-none"
        />
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => {
              setDraft(message.content);
              setEditing(false);
            }}
            className="rounded-full bg-background px-3.5 py-1.5 text-sm font-medium text-foreground hover:bg-muted"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={!draft.trim() || busy}
            className="rounded-full bg-foreground px-3.5 py-1.5 text-sm font-medium text-background hover:opacity-90 disabled:opacity-40"
          >
            Send
          </button>
        </div>
      </form>
    );
  }

  return (
    <div className="group flex flex-col items-end gap-1">
      <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-3xl bg-bubble px-4 py-2.5 text-sm leading-relaxed text-bubble-foreground">
        {message.content}
      </p>
      <div className="flex items-center gap-0.5 opacity-100 transition-opacity md:opacity-0 md:focus-within:opacity-100 md:group-hover:opacity-100">
        <button
          type="button"
          onClick={() => copy(message.content)}
          aria-label={copied ? 'Copied' : 'Copy message'}
          title={copied ? 'Copied' : 'Copy message'}
          className={actionButton}
        >
          {copied ? <Check className="h-4 w-4 text-primary" /> : <Copy className="h-4 w-4" />}
        </button>
        <button
          type="button"
          onClick={() => {
            setDraft(message.content);
            setEditing(true);
          }}
          disabled={busy}
          aria-label="Edit message"
          title="Edit message"
          className={actionButton}
        >
          <Pencil className="h-4 w-4" />
        </button>
        <VersionPager
          index={message.branchIndex ?? 0}
          total={message.branches?.length ?? 0}
          label="Prompt version"
          disabled={busy}
          onChange={onSelectBranch}
        />
      </div>
    </div>
  );
}
