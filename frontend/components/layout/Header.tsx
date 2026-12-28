'use client';

import { usePathname, useRouter } from 'next/navigation';
import { LogOut, Menu } from 'lucide-react';
import { createClient } from '@/lib/supabase/client';
import { ProjectSelector } from '@/components/chat/ProjectSelector';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';
import { useProjects } from '@/hooks/useWorkspaceData';
import { ThemeSwitcher } from '@/components/theme/ThemeSwitcher';
import { useSWRConfig } from 'swr';
import { apiClient } from '@/lib/api-client';

const pageTitles: Record<string, string> = {
  '/projects': 'Projects',
  '/documents': 'Documents',
};

export function Header({ onOpenSidebar }: { onOpenSidebar: () => void }) {
  const router = useRouter();
  const { cache, mutate } = useSWRConfig();
  const pathname = usePathname();
  const { selectedProjectId, setSelectedProjectId } = useWorkspace();
  const { projects, isLoading } = useProjects();
  const isChat = pathname === '/chat';
  const title = Object.entries(pageTitles).find(([prefix]) => pathname.startsWith(prefix))?.[1];

  const handleLogout = async () => {
    try {
      const { error } = await createClient().auth.signOut();
      if (error) throw error;
      for (const key of Array.from(cache.keys())) {
        await mutate(key, undefined, { revalidate: false });
        cache.delete(key);
      }
      apiClient.clearAuthToken();
      router.push('/login');
      router.refresh();
    } catch (error) {
      console.error(
        'Failed to end the local login session',
        error instanceof Error ? error.message : 'Unknown logout error',
      );
    }
  };

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-3 bg-background px-3 md:px-4">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={onOpenSidebar}
          aria-label="Open navigation"
          className="rounded-md p-2 text-muted-foreground hover:bg-muted hover:text-foreground md:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>
        {isChat ? (
          <ProjectSelector
            projects={projects}
            value={selectedProjectId}
            onChange={setSelectedProjectId}
            isLoading={isLoading}
          />
        ) : (
          title && <h1 className="truncate text-base font-semibold">{title}</h1>
        )}
      </div>

      <div className="flex items-center gap-1">
        <ThemeSwitcher />
        <button
          type="button"
          onClick={handleLogout}
          className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <LogOut className="h-4 w-4" />
          <span className="hidden sm:inline">Log out</span>
          <span className="sr-only sm:hidden">Log out</span>
        </button>
      </div>
    </header>
  );
}
