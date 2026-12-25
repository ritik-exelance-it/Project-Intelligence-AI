'use client';

import Link from 'next/link';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, FolderOpen } from 'lucide-react';
import { useParams, useRouter } from 'next/navigation';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { projectsApi } from '@/lib/api/projects';
import { Project } from '@/types/project';

export default function ProjectDetailPage() {
  const params = useParams<{ projectId: string }>();
  const router = useRouter();
  const supabase = useMemo(() => createClient(), []);
  const [project, setProject] = useState<Project | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [objectives, setObjectives] = useState('');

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
          setName(result.name);
          setDescription(result.description || '');
          setObjectives(result.objectives || '');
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
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [loadProject]);

  const saveProject = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!project) return;
    setSaving(true);
    setError(null);
    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session?.access_token) {
        throw new Error('Your login session has expired. Please sign in again.');
      }
      apiClient.setAuthToken(session.access_token);
      const updated = await projectsApi.update(project.id, {
        name,
        description,
        objectives,
      });
      setProject(updated);
      setEditing(false);
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : 'Failed to update project');
    } finally {
      setSaving(false);
    }
  };

  const archiveProject = async () => {
    if (!project || !window.confirm(`Archive "${project.name}"?`)) return;
    setSaving(true);
    setError(null);
    try {
      const { data: { session } } = await supabase.auth.getSession();
      if (!session?.access_token) {
        throw new Error('Your login session has expired. Please sign in again.');
      }
      apiClient.setAuthToken(session.access_token);
      await projectsApi.delete(project.id);
      router.replace('/projects');
      router.refresh();
    } catch (archiveError) {
      setError(archiveError instanceof Error ? archiveError.message : 'Failed to archive project');
      setSaving(false);
    }
  };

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

        {loading && (
          <div className="text-gray-500">Loading project...</div>
        )}

        {error && (
          <div className="p-4 rounded-md border border-red-200 bg-red-50 text-red-800 dark:bg-red-900/20 dark:text-red-200">
            {error}
          </div>
        )}

        {project && (
          <div className="bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg p-6">
            {editing ? (
              <form onSubmit={saveProject} className="space-y-4">
                <h1 className="text-2xl font-bold text-gray-900 dark:text-white">Edit Project</h1>
                <div>
                  <label htmlFor="project-name" className="block text-sm font-medium mb-2">Name *</label>
                  <input id="project-name" required value={name} onChange={(event) => setName(event.target.value)} className="w-full px-3 py-2 border rounded-md dark:bg-gray-700 dark:border-gray-600" />
                </div>
                <div>
                  <label htmlFor="project-description" className="block text-sm font-medium mb-2">Description</label>
                  <textarea id="project-description" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} className="w-full px-3 py-2 border rounded-md dark:bg-gray-700 dark:border-gray-600" />
                </div>
                <div>
                  <label htmlFor="project-objectives" className="block text-sm font-medium mb-2">Objectives</label>
                  <textarea id="project-objectives" rows={3} value={objectives} onChange={(event) => setObjectives(event.target.value)} className="w-full px-3 py-2 border rounded-md dark:bg-gray-700 dark:border-gray-600" />
                </div>
                <div className="flex justify-end gap-3">
                  <button type="button" onClick={() => setEditing(false)} className="px-4 py-2 border rounded-md">Cancel</button>
                  <button type="submit" disabled={saving} className="px-4 py-2 bg-primary text-white rounded-md disabled:opacity-50">{saving ? 'Saving...' : 'Save Changes'}</button>
                </div>
              </form>
            ) : (
              <>
                <div className="flex items-center justify-between mb-4">
                  <div className="flex items-center">
                    <FolderOpen className="w-8 h-8 text-primary mr-3" />
                    <h1 className="text-2xl font-bold text-gray-900 dark:text-white">{project.name}</h1>
                  </div>
                  <span
                    className={`px-2 py-1 text-xs font-semibold rounded-full ${
                      project.status === 'active'
                        ? 'bg-green-100 text-green-800'
                        : 'bg-gray-200 text-gray-800 dark:bg-gray-700 dark:text-gray-200'
                    }`}
                  >
                    {project.status}
                  </span>
                </div>
                {project.description && <p className="text-gray-600 dark:text-gray-400 mb-4">{project.description}</p>}
                {project.objectives && (
                  <div className="mb-4">
                    <h2 className="font-semibold text-gray-900 dark:text-white mb-1">Objectives</h2>
                    <p className="text-gray-600 dark:text-gray-400">{project.objectives}</p>
                  </div>
                )}
                <div className="flex flex-wrap gap-3">
                  <Link href={`/documents?project_id=${project.id}`} className="inline-flex px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90">View Documents</Link>
                  <button type="button" onClick={() => setEditing(true)} className="px-4 py-2 border border-gray-300 dark:border-gray-600 rounded-md">Edit Project</button>
                  {project.status === 'active' && (
                    <button type="button" onClick={archiveProject} disabled={saving} className="px-4 py-2 border border-red-300 text-red-700 rounded-md disabled:opacity-50">Archive Project</button>
                  )}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
