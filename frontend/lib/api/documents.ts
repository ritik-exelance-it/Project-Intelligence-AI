import { apiClient } from '@/lib/api-client';
import {
  CurrentUser,
  Document,
  DocumentPreview,
  DocumentUpdate,
  DocumentValidation,
} from '@/types/document';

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

    const authHeader = apiClient.getAuthHeader();
    const response = await fetch('/api/v1/documents/upload', {
      method: 'POST',
      body: formData,
      headers: authHeader
        ? {
            // The browser sets Content-Type with the multipart boundary.
            Authorization: authHeader,
          }
        : undefined,
    });

    const responseText = await response.text();
    let responseBody: unknown = null;
    if (responseText) {
      try {
        responseBody = JSON.parse(responseText);
      } catch {
        throw new Error(
          `Upload failed: the server returned a non-JSON response (${response.status}).`
        );
      }
    }

    if (!response.ok) {
      const detail =
        typeof responseBody === 'object'
        && responseBody !== null
        && 'detail' in responseBody
        && typeof responseBody.detail === 'string'
          ? responseBody.detail
          : `Upload failed (${response.status})`;
      throw new Error(detail);
    }

    return responseBody as Document;
  },

  update: async (documentId: string, document: DocumentUpdate) => {
    return apiClient.patch<Document>(`/api/v1/documents/${documentId}`, document);
  },

  delete: async (documentId: string) => {
    return apiClient.delete(`/api/v1/documents/${documentId}`);
  },

  currentUser: async () => {
    return apiClient.get<CurrentUser>('/api/v1/auth/me');
  },

  validation: async (documentId: string) => {
    return apiClient.get<DocumentValidation>(`/api/v1/documents/${documentId}/validation`);
  },

  preview: async (documentId: string, offset = 0) => {
    return apiClient.get<DocumentPreview>(`/api/v1/documents/${documentId}/preview`, {
      params: { offset },
    });
  },

  review: async (
    documentId: string,
    decision: 'approve' | 'reject',
    versionId: string,
    notes?: string,
  ) => {
    return apiClient.post(`/api/v1/documents/${documentId}/${decision}`, {
      version_id: versionId,
      notes: notes || null,
    });
  },

  retry: async (documentId: string) => {
    return apiClient.post(`/api/v1/documents/${documentId}/retry`);
  },
};
