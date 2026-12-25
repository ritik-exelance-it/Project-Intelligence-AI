'use client';

import { useEffect, useState } from 'react';
import { Send, Paperclip, ThumbsUp, ThumbsDown } from 'lucide-react';
import { useChatStream } from '@/hooks/useChatStream';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import type { Project } from '@/types/project';
import { useRouter } from 'next/navigation';

export default function ChatPage() {
  const [input, setInput] = useState('');
  const { messages, isStreaming, sendMessage, setFeedback } = useChatStream();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState('');
  const router = useRouter();

  useEffect(() => {
    let active = true;
    const loadProjects = async () => {
      const supabase = createClient();
      const { data: { session } } = await supabase.auth.getSession();
      if (!session?.access_token || !active) return;
      apiClient.setAuthToken(session.access_token);
      try {
        const result = await projectsApi.list({ status: 'active' });
        if (active) setProjects(result);
      } catch {
        if (active) setProjects([]);
      }
    };
    void loadProjects();
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || isStreaming) return;
    const submittedInput = input;
    setInput('');
    await sendMessage(submittedInput, selectedProjectId || undefined);
  };

  return (
    <div className="flex flex-col h-full">
      {/* Welcome Screen or Messages */}
      <div className="flex-1 overflow-y-auto p-6">
        {messages.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <div className="max-w-2xl">
              <h2 className="text-3xl font-bold text-gray-900 dark:text-white mb-4">
                Welcome to Project Intelligence AI
              </h2>
              <p className="text-lg text-gray-600 dark:text-gray-400 mb-8">
                Ask questions about your projects and documents. Get intelligent answers with source citations.
              </p>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <button type="button" onClick={() => setSelectedProjectId(projects[0]?.id || '')} className="p-4 border border-gray-200 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer text-left">
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2">
                    Single Project
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400">
                    Search within one specific project
                  </p>
                </button>
                <button type="button" onClick={() => setSelectedProjectId('')} className="p-4 border border-gray-200 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer text-left">
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2">
                    All Projects
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400">
                    Search across all your projects
                  </p>
                </button>
                <button type="button" onClick={() => setSelectedProjectId('')} className="p-4 border border-gray-200 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer text-left">
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2">
                    Compare Projects
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400">
                    Compare architectures and implementations
                  </p>
                </button>
                <button type="button" onClick={() => setSelectedProjectId(projects[0]?.id || '')} className="p-4 border border-gray-200 dark:border-gray-700 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 cursor-pointer text-left">
                  <h3 className="font-semibold text-gray-900 dark:text-white mb-2">
                    Deep Technical
                  </h3>
                  <p className="text-sm text-gray-600 dark:text-gray-400">
                    Architecture, integrations, and workflows
                  </p>
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="max-w-4xl mx-auto space-y-6">
            {messages.map((message) => (
              <div
                key={message.id}
                className={`flex ${
                  message.role === 'user' ? 'justify-end' : 'justify-start'
                }`}
              >
                <div
                  className={`max-w-3xl px-4 py-3 rounded-lg ${
                    message.role === 'user'
                      ? 'bg-primary text-white'
                      : 'bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700'
                  }`}
                >
                  <p className="text-sm whitespace-pre-wrap">{message.content}</p>
                  {message.citations && message.citations.length > 0 && (
                    <div className="mt-3 space-y-2">
                      {message.citations.map((citation, index) => (
                        <div
                          key={`${citation.title}-${citation.page ?? 'none'}-${index}`}
                          className="rounded border border-gray-200 dark:border-gray-600 px-3 py-2 text-xs"
                        >
                          <span className="font-medium">{citation.title}</span>
                          {citation.page != null && <span> - page {citation.page}</span>}
                        </div>
                      ))}
                    </div>
                  )}
                  {message.role === 'assistant' && message.content && (
                    <div className="mt-3 flex items-center gap-2">
                      <button
                        type="button"
                        aria-label="Helpful response"
                        aria-pressed={message.feedback === 'up'}
                        onClick={() => setFeedback(message.id, 'up')}
                        className={`p-1 hover:text-gray-700 dark:hover:text-gray-200 ${
                          message.feedback === 'up' ? 'text-primary' : 'text-gray-500 dark:text-gray-400'
                        }`}
                      >
                        <ThumbsUp className="h-4 w-4" />
                      </button>
                      <button
                        type="button"
                        aria-label="Unhelpful response"
                        aria-pressed={message.feedback === 'down'}
                        onClick={() => setFeedback(message.id, 'down')}
                        className={`p-1 hover:text-gray-700 dark:hover:text-gray-200 ${
                          message.feedback === 'down' ? 'text-red-600' : 'text-gray-500 dark:text-gray-400'
                        }`}
                      >
                        <ThumbsDown className="h-4 w-4" />
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Input Area */}
      <div className="border-t border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800">
        <form onSubmit={handleSubmit} className="max-w-4xl mx-auto p-4">
          <div className="mb-3">
            <label htmlFor="chat-project" className="sr-only">Project scope</label>
            <select
              id="chat-project"
              value={selectedProjectId}
              onChange={(event) => setSelectedProjectId(event.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm dark:border-gray-600 dark:bg-gray-700 dark:text-white"
            >
              <option value="">All projects</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex items-end space-x-2">
            <button
              type="button"
              onClick={() => {
                router.push('/documents');
              }}
              className="p-2 text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-gray-200"
            >
              <Paperclip className="w-5 h-5" />
            </button>
            <div className="flex-1">
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                placeholder="Ask a question about your projects..."
                rows={1}
                className="w-full px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-lg resize-none focus:outline-none focus:ring-2 focus:ring-primary dark:bg-gray-700 dark:text-white"
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSubmit(e);
                  }
                }}
              />
            </div>
            <button
              type="submit"
              disabled={!input.trim() || isStreaming}
              className="p-2 bg-primary text-white rounded-lg hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Send className="w-5 h-5" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
