export interface Project {
  id: string;
  name: string;
  slug: string;
  description?: string;
  objectives?: string;
  tech_stack?: Record<string, any>;
  status: string;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  slug: string;
  description?: string;
  objectives?: string;
  tech_stack?: Record<string, any>;
  status?: string;
}

export interface ProjectUpdate {
  name?: string;
  description?: string;
  objectives?: string;
  tech_stack?: Record<string, any>;
  status?: string;
}
