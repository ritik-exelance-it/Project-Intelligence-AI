"""Project service layer."""
from typing import Any, List, Optional
from app.models.project import Project, ProjectCreate, ProjectUpdate
from app.core.logging import get_logger

logger = get_logger(__name__)


class ProjectService:
    """Service for project operations."""
    
    def __init__(self, db: Any):
        self.db = db
    
    async def create_project(self, project: ProjectCreate, user_id: str) -> Project:
        """Create a new project."""
        try:
            data = {
                **project.model_dump(),
                "created_by": user_id,
            }
            
            result = self.db.table("projects").insert(data).execute()
            
            if result.data:
                logger.info(
                    "project_created",
                    project_id=result.data[0]["id"],
                    user_id=user_id,
                )
                return Project.model_validate(result.data[0])
            
            raise Exception("Failed to create project")
            
        except Exception as e:
            logger.error("project_creation_failed", error=str(e), user_id=user_id)
            raise
    
    async def get_project(self, project_id: str) -> Optional[Project]:
        """Get project by ID."""
        try:
            result = self.db.table("projects").select("*").eq("id", project_id).execute()
            
            if result.data and len(result.data) > 0:
                return Project.model_validate(result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("get_project_failed", error=str(e), project_id=project_id)
            raise
    
    async def list_projects(
        self, 
        user_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Project]:
        """List projects with optional filtering."""
        try:
            query = self.db.table("projects").select("*")
            
            if user_id:
                query = query.eq("created_by", user_id)
            
            if status:
                query = query.eq("status", status)
            
            result = query.order("created_at", desc=True).range(offset, offset + limit - 1).execute()
            
            return [Project.model_validate(item) for item in (result.data or [])]
            
        except Exception as e:
            logger.error("list_projects_failed", error=str(e))
            raise
    
    async def update_project(
        self, 
        project_id: str, 
        project_update: ProjectUpdate
    ) -> Optional[Project]:
        """Update a project."""
        try:
            # Only include fields that are set
            update_data = project_update.model_dump(exclude_unset=True)
            
            if not update_data:
                # Nothing to update
                return await self.get_project(project_id)
            
            result = (
                self.db.table("projects")
                .update(update_data)
                .eq("id", project_id)
                .execute()
            )
            
            if result.data and len(result.data) > 0:
                logger.info("project_updated", project_id=project_id)
                return Project.model_validate(result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("update_project_failed", error=str(e), project_id=project_id)
            raise
    
    async def delete_project(self, project_id: str) -> bool:
        """Delete a project (or mark as archived)."""
        try:
            # Soft delete by setting status to archived
            result = (
                self.db.table("projects")
                .update({"status": "archived"})
                .eq("id", project_id)
                .execute()
            )
            
            success = result.data and len(result.data) > 0
            
            if success:
                logger.info("project_archived", project_id=project_id)
            
            return success
            
        except Exception as e:
            logger.error("delete_project_failed", error=str(e), project_id=project_id)
            raise
    
    async def get_project_by_slug(self, slug: str) -> Optional[Project]:
        """Get project by slug."""
        try:
            result = self.db.table("projects").select("*").eq("slug", slug).execute()
            
            if result.data and len(result.data) > 0:
                return Project.model_validate(result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("get_project_by_slug_failed", error=str(e), slug=slug)
            raise
