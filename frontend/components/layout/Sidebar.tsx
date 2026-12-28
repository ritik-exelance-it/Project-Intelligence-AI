'use client';

import { useEffect } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { MessageSquare, FolderOpen, FileText, Plus, X, MessagesSquare } from 'lucide-react';
import clsx from 'clsx';
import { useConversations } from '@/hooks/useWorkspaceData';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { BrandMark } from '@/components/layout/BrandMark';

const navigation = [
  { name: 'Chat', href: '/chat', icon: MessagesSquare },
  { name: 'Projects', href: '/projects', icon: FolderOpen },
  { name: 'Documents', href: '/documents', icon: FileText },
];

type SidebarProps = {
  open: boolean;
  onClose: () => void;
};

export function Sidebar({ open, onClose }: SidebarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { startNewChat } = useWorkspace();
  const { conversations, isLoading } = useConversations();

  useEffect(() => {
    onClose();
    // Close the mobile drawer whenever the route changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  const handleNewChat = () => {
    startNewChat();
    if (pathname !== '/chat') router.push('/chat');
    onClose();
  };

  return (
    <>
      <div
        aria-hidden="true"
        onClick={onClose}
        className={clsx(
          'fixed inset-0 z-30 bg-foreground/40 transition-opacity md:hidden',
          open ? 'opacity-100' : 'pointer-events-none opacity-0',
        )}
      />
      <aside
        aria-label="Workspace navigation"
        className={clsx(
          'fixed inset-y-0 left-0 z-40 flex w-72 flex-col bg-sidebar text-sidebar-foreground transition-transform md:static md:w-64 md:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-sidebar-border px-5">
          <Link href="/chat" className="flex items-center gap-2.5" aria-label="CO.GPT home">
            <BrandMark />
            <span className="flex flex-col leading-tight">
              <span className="font-mono text-sm font-semibold tracking-wide">CO.GPT</span>
              <span className="text-xs text-sidebar-muted-foreground">Project Intelligence</span>
            </span>
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-md p-1.5 text-sidebar-muted-foreground hover:bg-sidebar-muted hover:text-sidebar-foreground md:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="px-3 pt-4">
          <button
            type="button"
            onClick={handleNewChat}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-3 py-2.5 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sidebar-foreground/60"
          >
            <Plus className="h-4 w-4" />
            New chat
          </button>
        </div>

        <nav aria-label="Primary" className="flex flex-col gap-1 px-3 pt-4">
          {navigation.map((item) => {
            const Icon = item.icon;
            const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.name}
                href={item.href}
                aria-current={isActive ? 'page' : undefined}
                className={clsx(
                  'flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-sidebar-muted text-sidebar-foreground'
                    : 'text-sidebar-muted-foreground hover:bg-sidebar-muted/60 hover:text-sidebar-foreground',
                )}
              >
                <Icon className="h-4 w-4" />
                {item.name}
              </Link>
            );
          })}
        </nav>

        <div className="mt-6 flex min-h-0 flex-1 flex-col">
          <h2 className="px-6 pb-2 font-mono text-xs font-medium uppercase tracking-wider text-sidebar-muted-foreground">
            Recent
          </h2>
          <div className="flex-1 overflow-y-auto px-3 pb-4">
            {isLoading ? (
              <ul className="flex flex-col gap-2 px-3" aria-label="Loading conversations">
                {[0, 1, 2].map((row) => (
                  <li key={row} className="h-4 animate-pulse rounded bg-sidebar-muted" />
                ))}
              </ul>
            ) : conversations.length === 0 ? (
              <p className="px-3 text-sm leading-relaxed text-sidebar-muted-foreground">
                Your conversations will appear here.
              </p>
            ) : (
              <ul className="flex flex-col gap-0.5">
                {conversations.map((conversation) => (
                  <li key={conversation.id}>
                    <Link
                      href={`/chat?conversation=${conversation.id}`}
                      className="flex items-center gap-3 rounded-md px-3 py-2 text-sm text-sidebar-muted-foreground transition-colors hover:bg-sidebar-muted/60 hover:text-sidebar-foreground"
                    >
                      <MessageSquare className="h-4 w-4 shrink-0" />
                      <span className="truncate">{conversation.title || 'Untitled conversation'}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="border-t border-sidebar-border px-5 py-3">
          <p className="text-xs leading-relaxed text-sidebar-muted-foreground">
            Answers are grounded in approved project documents.
          </p>
        </div>
      </aside>
    </>
  );
}
