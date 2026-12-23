import { apiClient } from '@/lib/api-client';
import { Project, ProjectCreate, ProjectUpdate } from '@/types/project';

export const projectsApi = {
  list: async (params?: { status?: string; limit?: number; offset?: number }) => {
    return apiClient.get<Project[]>('/api/v1/projects', { params });
  },

  get: async (projectId: string) => {
    return apiClient.get<Project>(`/api/v1/projects/${projectId}`);
  },

  create: async (project: ProjectCreate) => {
    return apiClient.post<Project>('/api/v1/projects', project);
  },

  update: async (projectId: string, project: ProjectUpdate) => {
    return apiClient.patch<Project>(`/api/v1/projects/${projectId}`, project);
  },

  delete: async (projectId: string) => {
    return apiClient.delete(`/api/v1/projects/${projectId}`);
  },
};
