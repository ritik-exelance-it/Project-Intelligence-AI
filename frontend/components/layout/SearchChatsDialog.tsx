'use client';

import { useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { Loader2, MessageSquare, Search, SquarePen } from 'lucide-react';
import clsx from 'clsx';
import { useChatSearch, useConversations, type ConversationSearchResult } from '@/hooks/useWorkspaceData';

type SearchChatsDialogProps = {
  open: boolean;
  onClose: () => void;
  onNewChat: () => void;
};

const RECENT_LIMIT = 12;
const SEARCH_DEBOUNCE_MS = 200;

export function SearchChatsDialog({ open, onClose, onNewChat }: SearchChatsDialogProps) {
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const { conversations } = useConversations();
  const { results: searchResults, isLoading: searching, error } = useChatSearch(debouncedQuery);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedQuery(query), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [query]);

  const hasQuery = query.trim().length > 0;
  const results: ConversationSearchResult[] = hasQuery
    ? (searchResults ?? [])
    : conversations.slice(0, RECENT_LIMIT);
  const pending = hasQuery && (searching || query !== debouncedQuery);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setQuery('');
      setDebouncedQuery('');
      setActiveIndex(0);
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open]);

  const openConversation = (id: string) => {
    onClose();
    router.push(`/chat?conversation=${id}`);
  };

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onClick={(event) => event.target === dialogRef.current && onClose()}
      aria-label="Search chats"
      className="m-auto w-[calc(100%-2rem)] max-w-xl rounded-2xl border border-border bg-popover p-0 text-popover-foreground shadow-2xl backdrop:bg-foreground/30 backdrop:backdrop-blur-sm"
    >
      <div className="flex items-center gap-3 border-b border-border px-4">
        <Search className="h-4 w-4 shrink-0 text-muted-foreground" />
        <label htmlFor="search-chats" className="sr-only">
          Search chats
        </label>
        <input
          id="search-chats"
          autoFocus
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActiveIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === 'ArrowDown') {
              event.preventDefault();
              setActiveIndex((index) => Math.min(index + 1, results.length - 1));
            } else if (event.key === 'ArrowUp') {
              event.preventDefault();
              setActiveIndex((index) => Math.max(index - 1, 0));
            } else if (event.key === 'Enter' && results[activeIndex]) {
              event.preventDefault();
              openConversation(results[activeIndex].id);
            }
          }}
          placeholder="Search chats..."
          className="h-14 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted-foreground"
        />
        {pending && <Loader2 className="h-4 w-4 shrink-0 animate-spin text-muted-foreground" aria-label="Searching" />}
        <kbd className="rounded-md border border-border px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">Esc</kbd>
      </div>

      <div className="scrollbar-thin flex max-h-96 flex-col gap-0.5 overflow-y-auto p-2">
        <button
          type="button"
          onClick={() => {
            onClose();
            onNewChat();
          }}
          className="flex items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm font-medium hover:bg-muted"
        >
          <SquarePen className="h-4 w-4 text-muted-foreground" />
          New chat
        </button>
        {results.length > 0 && (
          <p className="px-3 pb-1 pt-3 text-xs font-medium text-muted-foreground">{hasQuery ? 'Results' : 'Recent'}</p>
        )}
        <ul role="listbox" aria-label="Matching chats" className="flex flex-col gap-0.5">
          {results.map((conversation, index) => (
            <li key={conversation.id} role="option" aria-selected={index === activeIndex}>
              <button
                type="button"
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => openConversation(conversation.id)}
                className={clsx(
                  'flex w-full items-start gap-3 rounded-xl px-3 py-2.5 text-left text-sm',
                  index === activeIndex ? 'bg-muted' : 'hover:bg-muted',
                )}
              >
                <MessageSquare className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="truncate">{conversation.title || 'Untitled conversation'}</span>
                  {conversation.snippet && (
                    <span className="line-clamp-2 text-xs leading-relaxed text-muted-foreground">
                      {conversation.snippet}
                    </span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {hasQuery && error && (
          <p role="alert" className="px-3 py-6 text-center text-sm text-destructive">
            Search failed. Try again.
          </p>
        )}
        {hasQuery && !pending && !error && results.length === 0 && (
          <p className="px-3 py-6 text-center text-sm text-muted-foreground">No chats match &ldquo;{query}&rdquo;</p>
        )}
      </div>
    </dialog>
  );
}
