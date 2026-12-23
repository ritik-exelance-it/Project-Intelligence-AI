'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, FolderOpen } from 'lucide-react';
import { useParams } from 'next/navigation';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import { Project } from '@/types/project';

export default function ProjectDetailPage() {
  const params = useParams<{ projectId: string }>();
  const supabase = useMemo(() => createClient(), []);
  const [project, setProject] = useState<Project | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadProject = useCallback(async () => {
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (session?.access_token) {
      apiClient.setAuthToken(session.access_token);
    }
    return await projectsApi.get(
      Array.isArray(params.projectId)
        ? params.projectId[0]
        : params.projectId,
    );
  }, [params.projectId, supabase]);

  useEffect(() => {
    let active = true;
    loadProject()
      .then((result) => {
        if (active) {
          setProject(result);
        }
      })
      .catch((loadError: unknown) => {
        if (active) {
          setError(
            loadError instanceof Error
              ? loadError.message
              : 'Failed to load project',
          );
        }
      });
    return () => {
      active = false;
    };
  }, [loadProject]);

  return (
    <div className="p-6">
      <div className="max-w-4xl mx-auto">
        <Link
          href="/projects"
          className="inline-flex items-center text-sm text-gray-600 dark:text-gray-400 hover:text-gray-900 dark:hover:text-white mb-6"
        >
          <ArrowLeft className="w-4 h-4 mr-2" />
          Back to Projects
        </Link>

        {error && (
          <div className="p-4 rounded-md border border-red-200 bg-red-50 text-red-800 dark:bg-red-900/20 dark:text-red-200">
            {error}
          </div>
        )}

        {project && (
          <div className="bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg p-6">
            <div className="flex items-center mb-4">
              <FolderOpen className="w-8 h-8 text-primary mr-3" />
              <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
                {project.name}
              </h1>
            </div>
            {project.description && (
              <p className="text-gray-600 dark:text-gray-400 mb-4">
                {project.description}
              </p>
            )}
            {project.objectives && (
              <div className="mb-4">
                <h2 className="font-semibold text-gray-900 dark:text-white mb-1">
                  Objectives
                </h2>
                <p className="text-gray-600 dark:text-gray-400">
                  {project.objectives}
                </p>
              </div>
            )}
            <Link
              href="/documents"
              className="inline-flex px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90"
            >
              View Documents
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
