"""Document service layer."""
from typing import List, Optional, BinaryIO
from supabase import Client
from app.models.document import Document, DocumentCreate, DocumentUpdate, DocumentVersion
from app.core.logging import get_logger
import hashlib
import uuid

logger = get_logger(__name__)


class DocumentService:
    """Service for document operations."""
    
    def __init__(self, db: Client):
        self.db = db
    
    async def create_document(self, document: DocumentCreate, user_id: str) -> Document:
        """Create a new document record."""
        try:
            data = {
                **document.model_dump(),
                "uploaded_by": user_id,
                "status": "uploaded",
            }
            
            result = self.db.table("documents").insert(data).execute()
            
            if result.data:
                logger.info(
                    "document_created",
                    document_id=result.data[0]["id"],
                    user_id=user_id,
                )
                return Document(**result.data[0])
            
            raise Exception("Failed to create document")
            
        except Exception as e:
            logger.error("document_creation_failed", error=str(e), user_id=user_id)
            raise
    
    async def get_document(self, document_id: str) -> Optional[Document]:
        """Get document by ID."""
        try:
            result = self.db.table("documents").select("*").eq("id", document_id).execute()
            
            if result.data and len(result.data) > 0:
                return Document(**result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("get_document_failed", error=str(e), document_id=document_id)
            raise
    
    async def list_documents(
        self,
        project_id: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Document]:
        """List documents with optional filtering."""
        try:
            query = self.db.table("documents").select("*")
            
            if project_id:
                query = query.eq("project_id", project_id)
            
            if status:
                query = query.eq("status", status)
            
            result = query.order("created_at", desc=True).range(offset, offset + limit - 1).execute()
            
            return [Document(**item) for item in result.data]
            
        except Exception as e:
            logger.error("list_documents_failed", error=str(e))
            raise
    
    async def update_document(
        self,
        document_id: str,
        document_update: DocumentUpdate,
    ) -> Optional[Document]:
        """Update a document."""
        try:
            update_data = document_update.model_dump(exclude_unset=True)
            
            if not update_data:
                return await self.get_document(document_id)
            
            result = (
                self.db.table("documents")
                .update(update_data)
                .eq("id", document_id)
                .execute()
            )
            
            if result.data and len(result.data) > 0:
                logger.info("document_updated", document_id=document_id)
                return Document(**result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("update_document_failed", error=str(e), document_id=document_id)
            raise
    
    async def delete_document(self, document_id: str) -> bool:
        """Delete a document."""
        try:
            result = self.db.table("documents").delete().eq("id", document_id).execute()
            
            success = result.data and len(result.data) > 0
            
            if success:
                logger.info("document_deleted", document_id=document_id)
            
            return success
            
        except Exception as e:
            logger.error("delete_document_failed", error=str(e), document_id=document_id)
            raise
    
    def compute_file_hash(self, file_content: bytes) -> str:
        """Compute SHA-256 hash of file content."""
        return hashlib.sha256(file_content).hexdigest()
    
    async def upload_file_to_storage(
        self,
        file_content: bytes,
        filename: str,
        mime_type: str,
        document_id: str,
    ) -> str:
        """Upload file to Supabase Storage."""
        try:
            # Generate storage path
            file_extension = filename.split(".")[-1] if "." in filename else ""
            storage_filename = f"{document_id}/{uuid.uuid4()}.{file_extension}"
            
            # Upload to Supabase Storage
            result = self.db.storage.from_("documents").upload(
                storage_filename,
                file_content,
                {"content-type": mime_type}
            )
            
            logger.info(
                "file_uploaded_to_storage",
                document_id=document_id,
                storage_path=storage_filename,
            )
            
            return storage_filename
            
        except Exception as e:
            logger.error("file_upload_failed", error=str(e), document_id=document_id)
            raise
    
    async def create_document_version(
        self,
        document_id: str,
        filename: str,
        storage_path: str,
        mime_type: str,
        file_size: int,
        sha256_hash: str,
    ) -> DocumentVersion:
        """Create a new document version record."""
        try:
            # Get current version count
            existing_versions = (
                self.db.table("document_versions")
                .select("version_number")
                .eq("document_id", document_id)
                .order("version_number", desc=True)
                .limit(1)
                .execute()
            )
            
            version_number = 1
            if existing_versions.data and len(existing_versions.data) > 0:
                version_number = existing_versions.data[0]["version_number"] + 1
            
            data = {
                "document_id": document_id,
                "version_number": version_number,
                "original_filename": filename,
                "storage_path": storage_path,
                "mime_type": mime_type,
                "file_size": file_size,
                "sha256_hash": sha256_hash,
                "status": "uploaded",
            }
            
            result = self.db.table("document_versions").insert(data).execute()
            
            if result.data:
                version = DocumentVersion(**result.data[0])
                
                # Update document's current_version_id
                self.db.table("documents").update({
                    "current_version_id": version.id,
                    "status": "processing",
                }).eq("id", document_id).execute()
                
                logger.info(
                    "document_version_created",
                    document_id=document_id,
                    version_id=version.id,
                    version_number=version_number,
                )
                
                return version
            
            raise Exception("Failed to create document version")
            
        except Exception as e:
            logger.error(
                "document_version_creation_failed",
                error=str(e),
                document_id=document_id,
            )
            raise
