'use client';

import { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { Archive, MoreHorizontal, Pencil, Trash2 } from 'lucide-react';
import clsx from 'clsx';
import type { ConversationSummary } from '@/hooks/useWorkspaceData';

type ConversationItemProps = {
  conversation: ConversationSummary;
  active: boolean;
  onRename: (title: string) => void;
  onArchive: () => void;
  onDelete: () => void;
};

export function ConversationItem({ conversation, active, onRename, onArchive, onDelete }: ConversationItemProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [draft, setDraft] = useState(conversation.title);
  const rootRef = useRef<HTMLDivElement>(null);
  const title = conversation.title || 'Untitled conversation';

  useEffect(() => {
    if (!menuOpen) return;
    const close = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setMenuOpen(false);
        setConfirmingDelete(false);
      }
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [menuOpen]);

  if (renaming) {
    return (
      <form
        onSubmit={(event) => {
          event.preventDefault();
          setRenaming(false);
          if (draft.trim() && draft.trim() !== conversation.title) onRename(draft);
        }}
        className="px-1"
      >
        <label htmlFor={`rename-${conversation.id}`} className="sr-only">
          Rename conversation
        </label>
        <input
          id={`rename-${conversation.id}`}
          autoFocus
          value={draft}
          maxLength={500}
          onChange={(event) => setDraft(event.target.value)}
          onBlur={() => setRenaming(false)}
          onKeyDown={(event) => event.key === 'Escape' && setRenaming(false)}
          className="w-full rounded-lg border border-primary/60 bg-background px-2.5 py-1.5 text-sm text-foreground outline-none"
        />
      </form>
    );
  }

  return (
    <div ref={rootRef} className="group relative">
      <Link
        href={`/chat?conversation=${conversation.id}`}
        aria-current={active ? 'page' : undefined}
        className={clsx(
          'flex items-center rounded-lg py-2 pl-3 pr-9 text-sm transition-colors',
          active
            ? 'bg-sidebar-muted text-sidebar-foreground'
            : 'text-sidebar-foreground/85 hover:bg-sidebar-muted/70 hover:text-sidebar-foreground',
        )}
      >
        <span className="truncate">{title}</span>
      </Link>
      <button
        type="button"
        onClick={() => setMenuOpen((open) => !open)}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        aria-label={`Options for ${title}`}
        className={clsx(
          'absolute right-1 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-md text-sidebar-muted-foreground transition-opacity hover:text-sidebar-foreground focus-visible:opacity-100',
          menuOpen ? 'opacity-100' : 'opacity-100 md:opacity-0 md:group-hover:opacity-100',
        )}
      >
        <MoreHorizontal className="h-4 w-4" />
      </button>

      {menuOpen && (
        <div
          role="menu"
          className="absolute right-0 top-9 z-50 flex w-44 flex-col gap-0.5 rounded-xl border border-border bg-popover p-1 text-popover-foreground shadow-xl"
        >
          {confirmingDelete ? (
            <div className="flex flex-col gap-2 p-2">
              <p className="text-xs leading-relaxed text-muted-foreground">Delete this chat permanently?</p>
              <div className="flex gap-1.5">
                <button
                  type="button"
                  onClick={() => setConfirmingDelete(false)}
                  className="flex-1 rounded-md px-2 py-1 text-xs font-medium hover:bg-muted"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMenuOpen(false);
                    onDelete();
                  }}
                  className="flex-1 rounded-md bg-destructive px-2 py-1 text-xs font-medium text-destructive-foreground hover:bg-destructive/90"
                >
                  Delete
                </button>
              </div>
            </div>
          ) : (
            <>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setDraft(conversation.title);
                  setMenuOpen(false);
                  setRenaming(true);
                }}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-muted"
              >
                <Pencil className="h-4 w-4 text-muted-foreground" />
                Rename
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  onArchive();
                }}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm hover:bg-muted"
              >
                <Archive className="h-4 w-4 text-muted-foreground" />
                Archive
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => setConfirmingDelete(true)}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm text-destructive hover:bg-destructive/10"
              >
                <Trash2 className="h-4 w-4" />
                Delete
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}
