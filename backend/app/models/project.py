"""Project database models."""
from typing import Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class ProjectBase(BaseModel):
    """Base project fields."""
    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    objectives: Optional[str] = None
    tech_stack: dict = Field(default_factory=dict)


class ProjectCreate(ProjectBase):
    """Project creation model."""
    model_config = ConfigDict(extra="forbid")


class ProjectUpdate(BaseModel):
    """Project update model."""
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    objectives: Optional[str] = None
    tech_stack: Optional[dict] = None


class Project(ProjectBase):
    """Project model with all fields."""
    id: str
    status: str
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
