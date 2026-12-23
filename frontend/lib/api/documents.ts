import { apiClient } from '@/lib/api-client';
import { Document, DocumentUpdate } from '@/types/document';

export const documentsApi = {
  list: async (params?: { project_id?: string; status?: string; limit?: number; offset?: number }) => {
    return apiClient.get<Document[]>('/api/v1/documents', { params });
  },

  get: async (documentId: string) => {
    return apiClient.get<Document>(`/api/v1/documents/${documentId}`);
  },

  upload: async (projectId: string, title: string, file: File, description?: string) => {
    const formData = new FormData();
    formData.append('project_id', projectId);
    formData.append('title', title);
    formData.append('file', file);
    if (description) {
      formData.append('description', description);
    }

    const response = await fetch(`${process.env.NEXT_PUBLIC_API_URL}/api/v1/documents/upload`, {
      method: 'POST',
      body: formData,
      headers: {
        // Don't set Content-Type - browser will set it with boundary
        Authorization: apiClient['client'].defaults.headers.common['Authorization'] as string,
      },
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || 'Upload failed');
    }

    return response.json() as Promise<Document>;
  },

  update: async (documentId: string, document: DocumentUpdate) => {
    return apiClient.patch<Document>(`/api/v1/documents/${documentId}`, document);
  },

  delete: async (documentId: string) => {
    return apiClient.delete(`/api/v1/documents/${documentId}`);
  },
};
