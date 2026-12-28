'use client';

import { createContext, useCallback, useContext, useMemo, useState } from 'react';

type WorkspaceContextValue = {
  selectedProjectId: string;
  setSelectedProjectId: (projectId: string) => void;
  chatSessionKey: number;
  startNewChat: () => void;
};

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [chatSessionKey, setChatSessionKey] = useState(0);

  const startNewChat = useCallback(() => setChatSessionKey((key) => key + 1), []);

  const value = useMemo(
    () => ({ selectedProjectId, setSelectedProjectId, chatSessionKey, startNewChat }),
    [selectedProjectId, chatSessionKey, startNewChat],
  );

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace() {
  const context = useContext(WorkspaceContext);
  if (!context) throw new Error('useWorkspace must be used within WorkspaceProvider');
  return context;
}
