'use client';

import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import { ChatView } from '@/components/chat/ChatView';
import { useWorkspace } from '@/components/layout/WorkspaceProvider';

function ChatPageContent() {
  const { chatSessionKey } = useWorkspace();
  const searchParams = useSearchParams();
  const conversationId = searchParams.get('conversation');
  return <ChatView key={chatSessionKey} conversationId={conversationId} />;
}

export default function ChatPage() {
  return (
    <Suspense fallback={null}>
      <ChatPageContent />
    </Suspense>
  );
}
