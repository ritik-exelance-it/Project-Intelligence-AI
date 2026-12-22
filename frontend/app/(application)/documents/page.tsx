'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { FileText, Upload } from 'lucide-react';
import { createClient } from '@/lib/supabase/client';
import { apiClient } from '@/lib/api-client';
import { documentsApi } from '@/lib/api/documents';
import { projectsApi } from '@/lib/api/projects';
import { Document } from '@/types/document';
import { UploadDialog } from '@/components/documents/UploadDialog';

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<Document[]>([]);
  const [projectNames, setProjectNames] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [uploadDialogOpen, setUploadDialogOpen] = useState(false);
  const [selectedProjectId, setSelectedProjectId] = useState<string>('');
  const supabase = useMemo(() => createClient(), []);

  const fetchDocuments = useCallback(async () => {
    const { data: { session } } = await supabase.auth.getSession();
    if (session?.access_token) {
      apiClient.setAuthToken(session.access_token);
    }

    const [documentData, projectData] = await Promise.all([
      documentsApi.list(),
      projectsApi.list(),
    ]);
    return {
      documents: documentData,
      projectNames: Object.fromEntries(
        projectData.map((project) => [project.id, project.name])
      ),
    };
  }, [supabase]);

  const applyDocuments = useCallback(
    (result: Awaited<ReturnType<typeof fetchDocuments>>) => {
      setDocuments(result.documents);
      setProjectNames(result.projectNames);
    },
    []
  );

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    try {
      applyDocuments(await fetchDocuments());
    } catch (error) {
      console.error('Failed to load documents:', error);
    } finally {
      setLoading(false);
    }
  }, [applyDocuments, fetchDocuments]);

  useEffect(() => {
    let active = true;
    fetchDocuments()
      .then((result) => {
        if (active) {
          applyDocuments(result);
        }
      })
      .catch((error: unknown) => {
        if (active) {
          console.error('Failed to load documents:', error);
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

  const handleUploadClick = async () => {
    // For now, we'll need a project ID - in a real app you'd have a project selector
    // This is a placeholder - you should get the actual project ID
    setSelectedProjectId('placeholder-project-id');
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
          <button 
            onClick={handleUploadClick}
            className="flex items-center px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90"
          >
            <Upload className="w-4 h-4 mr-2" />
            Upload Document
          </button>
        </div>


        {selectedProjectId && (
          <UploadDialog
            projectId={selectedProjectId}
            isOpen={uploadDialogOpen}
            onClose={() => setUploadDialogOpen(false)}
            onSuccess={loadDocuments}
          />
        )}

        {documents.length === 0 ? (
          <div className="text-center py-12">
            <FileText className="w-16 h-16 mx-auto text-gray-400 mb-4" />
            <h3 className="text-lg font-medium text-gray-900 dark:text-white mb-2">
              No documents yet
            </h3>
            <p className="text-gray-600 dark:text-gray-400 mb-4">
              Upload your first document to get started
            </p>
            <button 
              onClick={handleUploadClick}
              className="inline-flex items-center px-4 py-2 bg-primary text-white rounded-md hover:bg-primary/90"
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
                  <tr key={doc.id}>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <div className="flex items-center">
                        <FileText className="w-5 h-5 text-gray-400 mr-3" />
                        <div className="text-sm font-medium text-gray-900 dark:text-white">
                          {doc.title}
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-600 dark:text-gray-400">
                      {projectNames[doc.project_id] || doc.project_id}
                    </td>
                    <td className="px-6 py-4 whitespace-nowrap">
                      <span className="px-2 inline-flex text-xs leading-5 font-semibold rounded-full bg-green-100 text-green-800">
                        {doc.status}
                      </span>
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
