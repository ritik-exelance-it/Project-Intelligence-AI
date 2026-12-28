export interface Document {
  id: string;
  project_id: string;
  title: string;
  description?: string;
  current_version_id?: string;
  status: string;
  uploaded_by?: string | null;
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
}

export interface CurrentUser {
  id: string;
  role: string;
}

export interface ValidationCheck {
  check_name: string;
  status: string;
  severity?: string | null;
  details?: string | null;
}

export interface DocumentValidation {
  document_version_id?: string | null;
  status: string;
  report?: { overall_status: string; risk_level?: string | null } | null;
  checks: ValidationCheck[];
  job?: { status: string; attempts: number; error_message?: string | null } | null;
}

export interface DocumentPreview {
  document_version_id?: string | null;
  text: string;
  offset: number;
  total_chars: number;
}
