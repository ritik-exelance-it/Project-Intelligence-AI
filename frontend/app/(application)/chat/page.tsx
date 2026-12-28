'use client';

import { ChatView } from '@/components/chat/ChatView';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';

export default function ChatPage() {
  const { chatSessionKey } = useWorkspace();
  return <ChatView key={chatSessionKey} />;
}
