'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { 
  MessageSquare, 
  FolderOpen, 
  FileText, 
  Plus,
  History
} from 'lucide-react';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';

export function Sidebar() {
  const pathname = usePathname();
  const [conversations, setConversations] = useState<Array<{ id: string; title: string }>>([]);

  useEffect(() => {
    const loadConversations = async () => {
      const supabase = createClient();
      const { data: { session } } = await supabase.auth.getSession();
      if (!session?.access_token) return;
      apiClient.setAuthToken(session.access_token);
      try {
        const result = await apiClient.get<Array<{ id: string; title: string }>>(
          '/api/v1/chat/conversations',
        );
        setConversations(result || []);
      } catch {
        setConversations([]);
      }
    };
    void loadConversations();
  }, []);

  const navigation = [
    { name: 'New Chat', href: '/chat', icon: Plus },
    { name: 'Conversations', href: '/chat', icon: History },
    { name: 'Projects', href: '/projects', icon: FolderOpen },
    { name: 'Documents', href: '/documents', icon: FileText },
  ];

  return (
    <div className="flex flex-col w-64 bg-white dark:bg-gray-800 border-r border-gray-200 dark:border-gray-700">
      <div className="flex items-center h-16 px-6 border-b border-gray-200 dark:border-gray-700">
        <h1 className="text-xl font-bold text-gray-900 dark:text-white">
          Intelligence AI
        </h1>
      </div>

      <nav className="flex-1 px-4 py-4 space-y-2 overflow-y-auto">
        {navigation.map((item) => {
          const Icon = item.icon;
          const isActive = pathname === item.href;
          
          return (
            <Link
              key={item.name}
              href={item.href}
              className={`flex items-center px-4 py-2 text-sm font-medium rounded-md transition-colors ${
                isActive
                  ? 'bg-primary text-white'
                  : 'text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700'
              }`}
            >
              <Icon className="w-5 h-5 mr-3" />
              {item.name}
            </Link>
          );
        })}
        
        {conversations.length > 0 && (
          <>
            <div className="pt-4 pb-2">
              <h3 className="px-4 text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase">
                Recent Conversations
              </h3>
            </div>
            {conversations.map((conv) => (
              <Link
                key={conv.id}
                href={`/chat?conversation=${conv.id}`}
                className="flex items-center px-4 py-2 text-sm text-gray-700 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700 rounded-md"
              >
                <MessageSquare className="w-4 h-4 mr-3" />
                <span className="truncate">{conv.title || 'Untitled'}</span>
              </Link>
            ))}
          </>
        )}
      </nav>
    </div>
  );
}
