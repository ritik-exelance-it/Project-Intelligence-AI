"""Project management endpoints."""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from supabase import Client

from app.api.deps import get_db, get_user
from app.core.security import AuthUser
from app.models.project import Project, ProjectCreate, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter()


@router.post("", response_model=Project, status_code=status.HTTP_201_CREATED)
async def create_project(
    project: ProjectCreate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Project:
    """
    Create a new project.
    
    - **name**: Project name (required)
    - **slug**: URL-safe identifier (required, must be unique)
    - **description**: Project description
    - **objectives**: Project objectives
    - **tech_stack**: Technology stack as JSON object
    """
    service = ProjectService(db)
    
    # Check if slug already exists
    existing = await service.get_project_by_slug(project.slug)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Project with slug '{project.slug}' already exists",
        )
    
    return await service.create_project(project, current_user.user_id)


@router.get("", response_model=List[Project])
async def list_projects(
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> List[Project]:
    """
    List all projects.
    
    - **status**: Filter by status (optional)
    - **limit**: Maximum number of results (default: 100)
    - **offset**: Number of results to skip (default: 0)
    """
    service = ProjectService(db)
    effective_status = status_filter or "active"
    return await service.list_projects(
        status=effective_status,
        limit=limit,
        offset=offset,
    )


@router.get("/{project_id}", response_model=Project)
async def get_project(
    project_id: str,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Project:
    """Get project details by ID."""
    service = ProjectService(db)
    project = await service.get_project(project_id)
    
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    
    return project


@router.patch("/{project_id}", response_model=Project)
async def update_project(
    project_id: str,
    project_update: ProjectUpdate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Project:
    """Update project details."""
    service = ProjectService(db)
    
    # Check if project exists
    existing = await service.get_project(project_id)
    if not existing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    
    project = await service.update_project(project_id, project_update)
    
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: str,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
):
    """Delete (archive) a project."""
    service = ProjectService(db)
    
    success = await service.delete_project(project_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    
    return None
