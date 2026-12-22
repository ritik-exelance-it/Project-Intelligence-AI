"""Document database models."""
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field


class DocumentBase(BaseModel):
    """Base document fields."""
    project_id: str
    title: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = None


class DocumentCreate(DocumentBase):
    """Document creation model."""
    pass


class DocumentUpdate(BaseModel):
    """Document update model."""
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    description: Optional[str] = None
    status: Optional[str] = None


class Document(DocumentBase):
    """Document model with all fields."""
    id: str
    current_version_id: Optional[str] = None
    status: str
    uploaded_by: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentVersionBase(BaseModel):
    """Base document version fields."""
    original_filename: str
    mime_type: str
    file_size: int


class DocumentVersion(DocumentVersionBase):
    """Document version with all fields."""
    id: str
    document_id: str
    version_number: int
    storage_path: str
    sha256_hash: Optional[str] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True
