"""Document service layer."""
from typing import Any, List, Optional
from postgrest.exceptions import APIError
from app.models.document import Document, DocumentCreate, DocumentUpdate, DocumentVersion
from app.core.logging import get_logger
import hashlib
import uuid

logger = get_logger(__name__)


class DuplicateDocumentError(Exception):
    """Raised when identical content already exists in the same project."""


class StorageCleanupError(Exception):
    """Raised when a Storage object could not be removed."""

    def __init__(self, message: str, storage_path: Optional[str] = None):
        super().__init__(message)
        self.storage_path = storage_path


class DocumentStorageError(Exception):
    """Raised when the private document storage bucket is unavailable."""


class DocumentService:
    """Service for document operations."""
    
    def __init__(self, db: Any):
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
                return Document.model_validate(result.data[0])
            
            raise Exception("Failed to create document")
            
        except Exception as e:
            logger.error("document_creation_failed", error=str(e), user_id=user_id)
            raise
    
    async def get_document(self, document_id: str) -> Optional[Document]:
        """Get document by ID."""
        try:
            result = self.db.table("documents").select("*").eq("id", document_id).execute()
            
            if result.data and len(result.data) > 0:
                return Document.model_validate(result.data[0])
            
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
            
            return [Document.model_validate(item) for item in (result.data or [])]
            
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
                return Document.model_validate(result.data[0])
            
            return None
            
        except Exception as e:
            logger.error("update_document_failed", error=str(e), document_id=document_id)
            raise
    
    async def delete_document(
        self,
        document_id: str,
        extra_storage_paths: Optional[List[str]] = None,
    ) -> bool:
        """Delete a document."""
        try:
            versions = (
                self.db.table("document_versions")
                .select("storage_path")
                .eq("document_id", document_id)
                .execute()
            )
            storage_paths = [
                version["storage_path"]
                for version in (versions.data or [])
                if version.get("storage_path")
            ]
            storage_paths.extend(extra_storage_paths or [])
            self.delete_storage_objects(storage_paths)

            result = self.db.table("documents").delete().eq("id", document_id).execute()
            
            success = result.data and len(result.data) > 0
            
            if success:
                logger.info("document_deleted", document_id=document_id)
            
            return success
            
        except Exception as e:
            logger.error("delete_document_failed", error=str(e), document_id=document_id)
            raise

    def delete_storage_objects(self, storage_paths: List[str]) -> None:
        """Remove Storage objects before deleting their database references."""
        unique_paths = list(dict.fromkeys(storage_paths))
        if not unique_paths:
            return

        try:
            self.db.storage.from_("documents").remove(unique_paths)
        except Exception as e:
            logger.error(
                "storage_cleanup_failed",
                error=str(e),
                path_count=len(unique_paths),
            )
            storage_path = unique_paths[0] if len(unique_paths) == 1 else None
            raise StorageCleanupError(
                "One or more document files could not be removed from Storage",
                storage_path=storage_path,
            ) from e
    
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
        storage_filename: Optional[str] = None
        try:
            try:
                buckets = self.db.storage.list_buckets()
                bucket_exists = any(
                    getattr(bucket, "id", None) == "documents"
                    or (
                        isinstance(bucket, dict)
                        and bucket.get("id") == "documents"
                    )
                    for bucket in (buckets or [])
                )
                if not bucket_exists:
                    try:
                        self.db.storage.create_bucket(
                            "documents",
                            options={"public": False},
                        )
                    except Exception as bucket_error:
                        raise DocumentStorageError(
                            "The private documents Storage bucket is missing or unavailable"
                        ) from bucket_error
            except DocumentStorageError:
                raise
            except Exception as bucket_lookup_error:
                logger.warning(
                    "document_bucket_lookup_failed",
                    error=str(bucket_lookup_error),
                )

            # Generate storage path
            file_extension = (
                f".{filename.rsplit('.', 1)[-1].lower()}" if "." in filename else ""
            )
            storage_filename = f"{document_id}/{uuid.uuid4()}{file_extension}"
            
            # Upload to Supabase Storage
            self.db.storage.from_("documents").upload(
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
            
        except Exception as upload_error:
            if storage_filename is not None:
                try:
                    self.delete_storage_objects([storage_filename])
                except StorageCleanupError as cleanup_error:
                    raise StorageCleanupError(
                        "Upload failed and its Storage object could not be removed",
                        storage_path=storage_filename,
                    ) from cleanup_error

            logger.error("file_upload_failed", error=str(upload_error), document_id=document_id)
            raise

    async def ensure_unique_file_hash(self, project_id: str, sha256_hash: str) -> None:
        """Reject content already stored in any document version in this project."""
        try:
            try:
                result = (
                    self.db.table("document_versions")
                    .select("id")
                    .eq("project_id", project_id)
                    .eq("sha256_hash", sha256_hash)
                    .limit(1)
                    .execute()
                )
                if result.data:
                    raise DuplicateDocumentError(
                        "A file with identical content already exists in this project"
                    )
            except APIError as e:
                if e.code != "42703":
                    raise

                # Compatibility with databases where migration
                # 20261222150000 has not been applied yet.
                versions = (
                    self.db.table("document_versions")
                    .select("document_id")
                    .eq("sha256_hash", sha256_hash)
                    .execute()
                )
                document_ids = [
                    version["document_id"]
                    for version in (versions.data or [])
                    if version.get("document_id")
                ]
                if document_ids:
                    documents = (
                        self.db.table("documents")
                        .select("id,project_id")
                        .in_("id", document_ids)
                        .execute()
                    )
                    if any(
                        document.get("project_id") == project_id
                        for document in (documents.data or [])
                    ):
                        raise DuplicateDocumentError(
                            "A file with identical content already exists in this project"
                        )
        except DuplicateDocumentError:
            raise
        except Exception as e:
            logger.error(
                "document_hash_check_failed",
                error=str(e),
                project_id=project_id,
            )
            raise
    
    async def create_validation_report(
        self,
        document_version_id: str,
        checks: List[Any],
    ) -> None:
        """Persist trust and integrity findings without auto-approving the upload."""
        requires_review = any(check[1] == "review_required" for check in checks)
        overall_status = "review_required" if requires_review else "passed"
        risk_level = "high" if requires_review else "low"

        report_result = (
            self.db.table("validation_reports")
            .insert({
                "document_version_id": document_version_id,
                "overall_status": overall_status,
                "risk_level": risk_level,
                "summary": "Document validation findings",
            })
            .execute()
        )
        if not report_result.data:
            raise Exception("Failed to create validation report")

        report_id = report_result.data[0]["id"]
        check_rows = [
            {
                "report_id": report_id,
                "check_name": check_name,
                "status": check_status,
                "severity": severity,
                "details": details,
            }
            for check_name, check_status, severity, details in checks
        ]
        self.db.table("validation_checks").insert(check_rows).execute()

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
            allocated_version_number = 1
            try:
                existing_versions = (
                    self.db.table("document_versions")
                    .select("version_number")
                    .eq("document_id", document_id)
                    .order("version_number", desc=True)
                    .limit(1)
                    .execute()
                )
                if existing_versions.data:
                    latest_number = existing_versions.data[0].get("version_number")
                    if isinstance(latest_number, int):
                        allocated_version_number = latest_number + 1
            except Exception as version_lookup_error:
                logger.warning(
                    "document_version_lookup_failed",
                    error=str(version_lookup_error),
                    document_id=document_id,
                )

            data = {
                "document_id": document_id,
                "version_number": allocated_version_number,
                "original_filename": filename,
                "storage_path": storage_path,
                "mime_type": mime_type,
                "file_size": file_size,
                "sha256_hash": sha256_hash,
                "status": "uploaded",
            }
            
            result = self.db.table("document_versions").insert(data).execute()
            
            if result.data:
                version = DocumentVersion.model_validate(result.data[0])
                
                # Update document's current_version_id
                self.db.table("documents").update({
                    "current_version_id": version.id,
                    "status": "uploaded",
                }).eq("id", document_id).execute()
                
                logger.info(
                    "document_version_created",
                    document_id=document_id,
                    version_id=version.id,
                    version_number=version.version_number,
                )
                
                return version
            
            raise Exception("Failed to create document version")
            
        except APIError as e:
            error_text = f"{e.message or ''} {getattr(e, 'details', '') or ''}"
            if (
                e.code == "23505"
                and "uq_document_versions_project_sha256_hash" in error_text
            ):
                raise DuplicateDocumentError(
                    "A file with identical content already exists in this project"
                ) from e

            logger.error(
                "document_version_creation_failed",
                error=str(e),
                document_id=document_id,
            )
            raise

        except Exception as e:
            logger.error(
                "document_version_creation_failed",
                error=str(e),
                document_id=document_id,
            )
            raise
