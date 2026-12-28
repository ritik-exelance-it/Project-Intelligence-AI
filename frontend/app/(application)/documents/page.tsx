'use client';

import { Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { FileText, Upload } from 'lucide-react';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { documentsApi } from '@/lib/api/documents';
import { projectsApi } from '@/lib/api/projects';
import { CurrentUser, Document } from '@/types/document';
import { DocumentDetailsPanel } from '@/components/documents/DocumentDetailsPanel';
import { StatusBadge } from '@/components/documents/StatusBadge';
import { PROCESSING_STATUSES } from '@/components/documents/status';
import { UploadDialog } from '@/components/documents/UploadDialog';
import { Project } from '@/types/project';

const POLL_INTERVAL_MS = 4000;

function DocumentsContent() {
  const searchParams = useSearchParams();
  const [documents, setDocuments] = useState<Document[]>([]);
  const [projectNames, setProjectNames] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);
  const [uploadProjectId, setUploadProjectId] = useState<string>('');
  const [selectedProjectId, setSelectedProjectId] = useState<string>(
    searchParams.get('project_id') || ''
  );
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);
  const [currentUser, setCurrentUser] = useState<CurrentUser | null>(null);
  const supabase = useMemo(() => createClient(), []);

  const fetchDocuments = useCallback(async () => {
    const { data: { session } } = await supabase.auth.getSession();
    if (session?.access_token) {
      apiClient.setAuthToken(session.access_token);
    }

    const [documentData, projectData] = await Promise.all([
      documentsApi.list(selectedProjectId ? { project_id: selectedProjectId } : undefined),
      projectsApi.list(),
    ]);
    return {
      documents: documentData,
      projects: projectData,
      projectNames: Object.fromEntries(
        projectData.map((project) => [project.id, project.name])
      ),
    };
  }, [selectedProjectId, supabase]);

  const applyDocuments = useCallback(
    (result: Awaited<ReturnType<typeof fetchDocuments>>) => {
      setDocuments(result.documents);
      setProjects(result.projects);
      setProjectNames(result.projectNames);
    },
    []
  );

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      applyDocuments(await fetchDocuments());
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load documents');
    } finally {
      setLoading(false);
    }
  }, [applyDocuments, fetchDocuments]);

  useEffect(() => {
    let active = true;
    fetchDocuments()
      .then((result) => {
        if (active) {
          setError(null);
          applyDocuments(result);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load documents');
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
  }, [applyDocuments, fetchDocuments]);

  // Who is signed in decides which actions are offered; the API enforces it regardless.
  useEffect(() => {
    if (loading) return;
    let active = true;
    documentsApi
      .currentUser()
      .then((user) => {
        if (active) setCurrentUser(user);
      })
      .catch(() => {
        if (active) setCurrentUser(null);
      });
    return () => {
      active = false;
    };
  }, [loading]);

  // Update rows in place, without the full-page loading state.
  const refreshDocuments = useCallback(async () => {
    const result = await fetchDocuments();
    applyDocuments(result);
  }, [applyDocuments, fetchDocuments]);

  const isProcessing = documents.some((doc) => PROCESSING_STATUSES.includes(doc.status));

  useEffect(() => {
    if (!isProcessing) return;
    let active = true;
    let inFlight = false;
    const timer = window.setInterval(async () => {
      if (inFlight || document.hidden) return;
      inFlight = true;
      try {
        const result = await fetchDocuments();
        if (active) applyDocuments(result);
      } catch {
        // A missed poll is harmless; the next one tries again.
      } finally {
        inFlight = false;
      }
    }, POLL_INTERVAL_MS);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [applyDocuments, fetchDocuments, isProcessing]);

  const selectedDocument = documents.find((doc) => doc.id === selectedDocumentId);

  const handleUploadClick = () => {
    if (projects.length === 0) {
      setError('Create a project before uploading a document.');
      return;
    }
    setUploadProjectId(selectedProjectId || projects[0].id);
    setUploadDialogOpen(true);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-full">
        <div className="text-gray-500">Loading documents...</div>
      </div>
    );
  }

  return (
    <div className="p-6">
      <div className="max-w-6xl mx-auto">
        <div className="flex justify-between items-center mb-6">
          <h1 className="text-2xl font-bold text-gray-900 dark:text-white">
            Documents
          </h1>
          <div className="flex items-center gap-3">
            {projects.length > 0 && (
              <select
                value={selectedProjectId}
                onChange={(event) => setSelectedProjectId(event.target.value)}
                className="px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-md bg-white dark:bg-gray-700 text-gray-900 dark:text-white"
                aria-label="Project"
              >
                <option value="">All projects</option>
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
            )}
            <button
              onClick={handleUploadClick}
              disabled={projects.length === 0}
              className="flex items-center px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Upload className="w-4 h-4 mr-2" />
              Upload Document
            </button>
          </div>
        </div>


        {error && (
          <div className="mb-4 p-4 bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-800 dark:text-red-200 rounded-md text-sm">
            {error}
          </div>
        )}

        {uploadProjectId && (
          <UploadDialog
            projectId={uploadProjectId}
            isOpen={uploadDialogOpen}
            onClose={() => setUploadDialogOpen(false)}
            onSuccess={loadDocuments}
          />
        )}

        {selectedDocument && (
          <DocumentDetailsPanel
            key={selectedDocument.id}
            document={selectedDocument}
            currentUser={currentUser}
            onClose={() => setSelectedDocumentId(null)}
            onChanged={refreshDocuments}
          />
        )}

        {documents.length === 0 ? (
          <div className="text-center py-12">
            <FileText className="w-16 h-16 mx-auto text-gray-400 mb-4" />
            <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
              No documents yet
            </h3>
            <p className="text-gray-600 dark:text-gray-400 mb-4">
              {projects.length === 0
                ? 'Create a project first before uploading documents'
                : 'Upload your first document to get started'}
            </p>
            <button 
              onClick={handleUploadClick}
              disabled={projects.length === 0}
              className="inline-flex items-center px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Upload className="w-4 h-4 mr-2" />
              Upload Document
            </button>
          </div>
        ) : (
          <div className="bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg overflow-hidden">
            <table className="min-w-full divide-y divide-gray-200 dark:divide-gray-700">
              <thead className="bg-gray-50 dark:bg-gray-900">
                <tr>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    Name
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    Project
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 dark:text-gray-400 uppercase tracking-wider">
                    Uploaded
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
                {documents.map((doc) => (
                  <tr
                    key={doc.id}
                    onClick={() => setSelectedDocumentId(doc.id)}
                    className="cursor-pointer hover:bg-gray-50 dark:hover:bg-gray-700/50"
                  >
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="flex items-center">
                        <FileText className="w-5 h-5 text-gray-400 mr-3" />
                        <button
                          type="button"
                          onClick={() => setSelectedDocumentId(doc.id)}
                          aria-haspopup="dialog"
                          className="text-left text-sm font-medium text-gray-900 dark:text-white hover:underline"
                        >
                          {doc.title}
                        </button>
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-600 dark:text-gray-400">
                      {projectNames[doc.project_id] || doc.project_id}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <StatusBadge status={doc.status} />
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-600 dark:text-gray-400">
                      {new Date(doc.created_at).toLocaleDateString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default function DocumentsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex items-center justify-center h-full">
          <div className="text-gray-500">Loading documents...</div>
        </div>
      }
    >
      <DocumentsContent />
    </Suspense>
  );
}
