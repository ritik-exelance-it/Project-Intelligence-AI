'use client';

import { Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { Archive, Folder, FolderOpen, FileText, Search, SquarePen, X } from 'lucide-react';
import clsx from 'clsx';
import { useConversations, useProjects } from '@/hooks/useWorkspaceData';
import { ArchivedChatsDialog } from '@/components/layout/ArchivedChatsDialog';
import type { ConversationSummary } from '@/hooks/useWorkspaceData';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { BrandMark } from '@/components/layout/BrandMark';
import { ConversationItem } from '@/components/layout/ConversationItem';
import { SearchChatsDialog } from '@/components/layout/SearchChatsDialog';

const navigation = [
  { name: 'Projects', href: '/projects', icon: FolderOpen },
  { name: 'Documents', href: '/documents', icon: FileText },
];

type SidebarProps = {
  open: boolean;
  onClose: () => void;
};

const DAY = 24 * 60 * 60 * 1000;

function groupByRecency(conversations: ConversationSummary[]) {
  const now = Date.now();
  const groups: { label: string; items: ConversationSummary[] }[] = [
    { label: 'Today', items: [] },
    { label: 'Previous 7 days', items: [] },
    { label: 'Previous 30 days', items: [] },
    { label: 'Older', items: [] },
  ];
  conversations.forEach((conversation) => {
    const age = conversation.created_at ? now - new Date(conversation.created_at).getTime() : Infinity;
    const index = age < DAY ? 0 : age < 7 * DAY ? 1 : age < 30 * DAY ? 2 : 3;
    groups[index].items.push(conversation);
  });
  return groups.filter((group) => group.items.length > 0);
}

function ProjectFolders({ onOpenProject }: { onOpenProject: (projectId: string) => void }) {
  const searchParams = useSearchParams();
  const router = useRouter();
  const activeId = searchParams.get('conversation');
  const { projects } = useProjects();
  const { selectedProjectId } = useWorkspace();
  const { conversations, renameConversation, archiveConversation, deleteConversation } = useConversations();
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const activeProjects = projects.filter((project) => project.status !== 'archived');
  if (activeProjects.length === 0) return null;

  const toggle = (id: string) =>
    setExpanded((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <section aria-label="Projects" className="flex flex-col gap-0.5">
      <h2 className="px-3 pb-1 text-xs font-medium text-sidebar-muted-foreground">Projects</h2>
      <ul className="flex flex-col gap-0.5">
        {activeProjects.map((project) => {
          const chats = conversations.filter((conversation) => conversation.project_id === project.id);
          const isOpen = expanded.has(project.id) || chats.some((chat) => chat.id === activeId);
          return (
            <li key={project.id} className="flex flex-col gap-0.5">
              <div
                className={clsx(
                  'group flex items-center rounded-lg text-sm transition-colors hover:bg-sidebar-muted/70',
                  selectedProjectId === project.id && 'bg-sidebar-muted/60',
                )}
              >
                <button
                  type="button"
                  onClick={() => toggle(project.id)}
                  aria-expanded={isOpen}
                  aria-label={`${isOpen ? 'Collapse' : 'Expand'} ${project.name}`}
                  className="flex h-8 w-8 shrink-0 items-center justify-center text-sidebar-muted-foreground hover:text-sidebar-foreground"
                >
                  {isOpen ? <FolderOpen className="h-4 w-4" /> : <Folder className="h-4 w-4" />}
                </button>
                <button
                  type="button"
                  onClick={() => onOpenProject(project.id)}
                  title={`New chat in ${project.name}`}
                  className="flex min-w-0 flex-1 items-center gap-2 py-2 pr-2 text-left"
                >
                  <span className="truncate">{project.name}</span>
                  {chats.length > 0 && (
                    <span className="ml-auto shrink-0 text-xs text-sidebar-muted-foreground">{chats.length}</span>
                  )}
                </button>
              </div>
              {isOpen && (
                <ul className="ml-4 flex flex-col gap-0.5 border-l border-sidebar-border pl-2">
                  {chats.length === 0 ? (
                    <li className="px-3 py-1.5 text-xs text-sidebar-muted-foreground">No chats yet</li>
                  ) : (
                    chats.map((conversation) => (
                      <li key={conversation.id}>
                        <ConversationItem
                          conversation={conversation}
                          active={conversation.id === activeId}
                          onRename={(title) => void renameConversation(conversation.id, title)}
                          onArchive={() => {
                            void archiveConversation(conversation.id);
                            if (conversation.id === activeId) router.push('/chat');
                          }}
                          onDelete={() => {
                            void deleteConversation(conversation.id);
                            if (conversation.id === activeId) router.push('/chat');
                          }}
                        />
                      </li>
                    ))
                  )}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ConversationList() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const activeId = searchParams.get('conversation');
  const { projects, isLoading: projectsLoading } = useProjects();
  const { conversations: allConversations, isLoading, renameConversation, archiveConversation, deleteConversation } =
    useConversations();
  const activeProjectIds = new Set(
    projects.filter((project) => project.status !== 'archived').map((project) => project.id),
  );
  const conversations = projectsLoading
    ? []
    : allConversations.filter(
        (conversation) => !conversation.project_id || !activeProjectIds.has(conversation.project_id),
      );

  if (isLoading || projectsLoading) {
    return (
      <ul className="flex flex-col gap-3 px-3 pt-2" aria-label="Loading conversations">
        {[0, 1, 2, 3].map((row) => (
          <li key={row} className="h-4 animate-pulse rounded bg-sidebar-muted" />
        ))}
      </ul>
    );
  }

  if (conversations.length === 0) {
    return <p className="px-3 text-sm leading-relaxed text-sidebar-muted-foreground">Your chats will appear here.</p>;
  }

  return (
    <div className="flex flex-col gap-5">
      {groupByRecency(conversations).map((group) => (
        <section key={group.label} aria-label={group.label} className="flex flex-col gap-0.5">
          <h2 className="px-3 pb-1 text-xs font-medium text-sidebar-muted-foreground">{group.label}</h2>
          <ul className="flex flex-col gap-0.5">
            {group.items.map((conversation) => (
              <li key={conversation.id}>
                <ConversationItem
                  conversation={conversation}
                  active={conversation.id === activeId}
                  onRename={(title) => void renameConversation(conversation.id, title)}
                  onArchive={() => {
                    void archiveConversation(conversation.id);
                    if (conversation.id === activeId) router.push('/chat');
                  }}
                  onDelete={() => {
                    void deleteConversation(conversation.id);
                    if (conversation.id === activeId) router.push('/chat');
                  }}
                />
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

export function Sidebar({ open, onClose }: SidebarProps) {
  const pathname = usePathname();
  const router = useRouter();
  const { startNewChat, setSelectedProjectId } = useWorkspace();
  const [searchOpen, setSearchOpen] = useState(false);
  const [archivedOpen, setArchivedOpen] = useState(false);

  const resetToNewChat = () => {
    const onChatWithConversation =
      pathname === '/chat' && new URLSearchParams(window.location.search).has('conversation');
    if (!onChatWithConversation) startNewChat();
    router.push('/chat');
  };

  const handleOpenProject = (projectId: string) => {
    setSelectedProjectId(projectId);
    resetToNewChat();
    onClose();
  };

  useEffect(() => {
    onClose();
    // Close the mobile drawer whenever the route changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setSearchOpen(true);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);

  const handleNewChat = () => {
    resetToNewChat();
    onClose();
  };

  const rowClass =
    'flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm text-sidebar-foreground transition-colors hover:bg-sidebar-muted/70';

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
          'fixed inset-y-0 left-0 z-40 flex w-72 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-transform md:static md:w-64 md:translate-x-0',
          open ? 'translate-x-0' : '-translate-x-full',
        )}
      >
        <div className="flex h-14 items-center justify-between px-3">
          <Link href="/chat" className="flex items-center gap-2.5 rounded-lg px-2 py-1.5" aria-label="CO.GPT home">
            <BrandMark className="h-7 w-7" />
            <span className="text-[15px] font-semibold tracking-tight">CO.GPT</span>
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close navigation"
            className="rounded-lg p-2 text-sidebar-muted-foreground hover:bg-sidebar-muted hover:text-sidebar-foreground md:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav aria-label="Primary" className="flex flex-col gap-0.5 px-2">
          <button type="button" onClick={handleNewChat} className={rowClass}>
            <SquarePen className="h-4 w-4" />
            New chat
          </button>
          <button type="button" onClick={() => setSearchOpen(true)} className={clsx(rowClass, 'group')}>
            <Search className="h-4 w-4" />
            Search chats
            <kbd className="ml-auto hidden font-mono text-[11px] text-sidebar-muted-foreground group-hover:inline">
              Ctrl K
            </kbd>
          </button>
          {navigation.map((item) => {
            const Icon = item.icon;
            const isActive = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.name}
                href={item.href}
                aria-current={isActive ? 'page' : undefined}
                className={clsx(rowClass, isActive && 'bg-sidebar-muted')}
              >
                <Icon className="h-4 w-4" />
                {item.name}
              </Link>
            );
          })}
        </nav>

        <div className="scrollbar-thin mt-5 flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto px-2 pb-4">
          <Suspense fallback={null}>
            <ProjectFolders onOpenProject={handleOpenProject} />
            <ConversationList />
          </Suspense>
        </div>

        <div className="flex flex-col gap-2 border-t border-sidebar-border px-2 py-3">
          <button type="button" onClick={() => setArchivedOpen(true)} className={rowClass}>
            <Archive className="h-4 w-4" />
            Archived chats
          </button>
          <p className="px-3 text-xs leading-relaxed text-sidebar-muted-foreground">
            Answers are grounded in approved project documents.
          </p>
        </div>
      </aside>

      <SearchChatsDialog open={searchOpen} onClose={() => setSearchOpen(false)} onNewChat={handleNewChat} />
      <ArchivedChatsDialog open={archivedOpen} onClose={() => setArchivedOpen(false)} />
    </>
  );
}
