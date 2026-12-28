'use client';

import { useEffect, useRef } from 'react';
import { useRouter } from 'next/navigation';
import { ArchiveRestore, MessageSquare, Trash2, X } from 'lucide-react';
import { useArchivedConversations } from '@/hooks/useWorkspaceData';

type ArchivedChatsDialogProps = {
  open: boolean;
  onClose: () => void;
};

const dateFormatter = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' });

export function ArchivedChatsDialog({ open, onClose }: ArchivedChatsDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const { archived, isLoading, error, unarchiveConversation, deleteArchivedConversation } =
    useArchivedConversations(open);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    else if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      onClick={(event) => event.target === dialogRef.current && onClose()}
      aria-labelledby="archived-chats-title"
      className="m-auto w-[calc(100%-2rem)] max-w-xl rounded-2xl border border-border bg-popover p-0 text-popover-foreground shadow-2xl backdrop:bg-foreground/30 backdrop:backdrop-blur-sm"
    >
      <div className="flex items-center justify-between border-b border-border px-5 py-4">
        <h2 id="archived-chats-title" className="text-base font-semibold">
          Archived chats
        </h2>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close archived chats"
          className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="scrollbar-thin flex max-h-96 flex-col overflow-y-auto p-2">
        {isLoading && <p className="px-3 py-6 text-center text-sm text-muted-foreground">Loading archived chats...</p>}
        {error && (
          <p role="alert" className="px-3 py-6 text-center text-sm text-destructive">
            Could not load archived chats.
          </p>
        )}
        {!isLoading && !error && archived.length === 0 && (
          <p className="px-3 py-6 text-center text-sm leading-relaxed text-muted-foreground">
            You have no archived chats. Archive a chat from its sidebar menu to tuck it away here.
          </p>
        )}
        <ul className="flex flex-col gap-0.5">
          {archived.map((conversation) => {
            const title = conversation.title || 'Untitled conversation';
            return (
              <li key={conversation.id} className="group flex items-center gap-1 rounded-xl pr-1 hover:bg-muted">
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    router.push(`/chat?conversation=${conversation.id}`);
                  }}
                  className="flex min-w-0 flex-1 items-center gap-3 px-3 py-2.5 text-left text-sm"
                >
                  <MessageSquare className="h-4 w-4 shrink-0 text-muted-foreground" />
                  <span className="truncate">{title}</span>
                  {conversation.archived_at && (
                    <span className="ml-auto shrink-0 text-xs text-muted-foreground">
                      {dateFormatter.format(new Date(conversation.archived_at))}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => void unarchiveConversation(conversation.id)}
                  aria-label={`Unarchive ${title}`}
                  title="Unarchive"
                  className="rounded-lg p-2 text-muted-foreground hover:bg-background hover:text-foreground"
                >
                  <ArchiveRestore className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (window.confirm(`Delete "${title}" permanently?`)) void deleteArchivedConversation(conversation.id);
                  }}
                  aria-label={`Delete ${title}`}
                  title="Delete"
                  className="rounded-lg p-2 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </dialog>
  );
}
