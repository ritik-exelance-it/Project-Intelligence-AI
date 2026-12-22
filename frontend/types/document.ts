export interface Document {
  id: string;
  project_id: string;
  title: string;
  description?: string;
  current_version_id?: string;
  status: string;
  uploaded_by: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentCreate {
  project_id: string;
  title: string;
  description?: string;
}

export interface DocumentUpdate {
  title?: string;
  description?: string;
  status?: string;
}
