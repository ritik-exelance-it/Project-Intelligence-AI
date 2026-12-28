"""Document management endpoints."""
from typing import List, Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Form
from supabase import Client

from app.api.deps import get_db, get_user
from app.core.security import AuthUser
from app.core.config import settings
from app.core.file_validation import (
    FileValidationError,
    UploadLimitExceeded,
    read_upload_limited,
    validate_file_metadata,
)
from app.models.document import Document, DocumentCreate, DocumentUpdate
from app.services.document_service import (
    DocumentService,
    DuplicateDocumentError,
    DocumentStorageError,
    StorageCleanupError,
)
from app.services.project_service import ProjectService
from app.core.logging import get_logger
from app.ingestion.trust_checker import extract_document_text_for_trust, scan_trust
from app.ingestion.validator import validate_document

logger = get_logger(__name__)

router = APIRouter()


@router.post("/upload", response_model=Document, status_code=status.HTTP_201_CREATED)
async def upload_document(
    project_id: UUID = Form(...),
    title: str = Form(..., min_length=1, max_length=500),
    description: Optional[str] = Form(None),
    file: UploadFile = File(...),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Document:
    """
    Upload a new document.
    
    - **project_id**: Project to associate document with
    - **title**: Document title
    - **description**: Document description (optional)
    - **file**: File to upload
    """
    service = DocumentService(db)
    project_service = ProjectService(db)
    project = await project_service.get_project(str(project_id))
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    if project.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Archived projects cannot accept uploads",
        )

    project_id_value = str(project_id)
    
    filename = file.filename
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required",
        )

    try:
        file_extension, mime_type = validate_file_metadata(
            filename,
            file.content_type,
            settings.allowed_extensions_list,
        )
        file_content = await read_upload_limited(file, settings.max_file_size_bytes)
        integrity_checks = validate_document(
            filename=filename,
            content_type=file.content_type or "",
            file_content=file_content,
            allowed_extensions=settings.allowed_extensions_list,
            max_archive_expanded_size_bytes=settings.max_archive_expanded_size_bytes,
            max_archive_entries=settings.DOCX_XLSX_MAX_ENTRIES,
        )
        failed_integrity = next(
            (check for check in integrity_checks if check[1] == "failed"),
            None,
        )
        if failed_integrity is not None:
            detail = failed_integrity[3]
            error_status = (
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
                if "exceeds the configured" in detail or "more entries" in detail
                else status.HTTP_400_BAD_REQUEST
            )
            raise HTTPException(
                status_code=error_status,
                detail=detail,
            )
    except UploadLimitExceeded as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except FileValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    file_size = len(file_content)
    
    # Compute file hash
    file_hash = service.compute_file_hash(file_content)
    
    try:
        await service.ensure_unique_file_hash(project_id_value, file_hash)
    except DuplicateDocumentError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    # Create document record
    document_create = DocumentCreate(
        project_id=project_id_value,
        title=title,
        description=description,
    )
    document = await service.create_document(document_create, current_user.user_id)
    storage_path: Optional[str] = None
    
    try:
        # Upload file to storage
        storage_path = await service.upload_file_to_storage(
            file_content,
            filename,
            mime_type,
            document.id,
        )
        
        # Create document version
        document_version = await service.create_document_version(
            document_id=document.id,
            filename=filename,
            storage_path=storage_path,
            mime_type=mime_type,
            file_size=file_size,
            sha256_hash=file_hash,
        )

        trust_extract = extract_document_text_for_trust(file_extension, file_content)
        trust_checks = scan_trust(
            trust_extract.text,
            metadata_texts=[title, description or "", filename],
            parse_failed=trust_extract.parse_failed,
            truncated=trust_extract.truncated,
            parse_error=trust_extract.error,
        )
        validation_checks = [
            *integrity_checks,
            *trust_checks,
        ]
        await service.create_validation_report(
            document_version_id=document_version.id,
            checks=validation_checks,
        )
        next_status = (
            "review_required"
            if any(check[1] == "review_required" for check in validation_checks)
            else "pending_review"
        )
        db.table("document_versions").update({"status": next_status}).eq(
            "id", document_version.id
        ).execute()
        db.table("documents").update({"status": next_status}).eq(
            "id", document.id
        ).execute()
        
        # Get updated document
        updated_document = await service.get_document(document.id)
        
        logger.info(
            "document_uploaded",
            document_id=document.id,
            filename=filename,
            size=file_size,
            user_id=current_user.user_id,
        )
        
        return updated_document or document
        
    except Exception as e:
        cleanup_paths = [storage_path] if storage_path else []
        if isinstance(e, StorageCleanupError) and e.storage_path:
            cleanup_paths.append(e.storage_path)

        try:
            await service.delete_document(
                document.id,
                extra_storage_paths=cleanup_paths,
            )
        except Exception as cleanup_error:
            logger.error(
                "document_upload_cleanup_failed",
                error=str(cleanup_error),
                document_id=document.id,
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Upload failed and cleanup could not be completed",
            ) from cleanup_error

        if isinstance(e, DuplicateDocumentError):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=str(e),
            ) from e
        if isinstance(e, DocumentStorageError):
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=str(e),
            ) from e

        logger.error("document_upload_failed", error=str(e), document_id=document.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload document",
        ) from e


@router.get("", response_model=List[Document])
async def list_documents(
    project_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> List[Document]:
    """
    List documents.
    
    - **project_id**: Filter by project (optional)
    - **status**: Filter by status (optional)
    - **limit**: Maximum number of results
    - **offset**: Number of results to skip
    """
    service = DocumentService(db)
    return await service.list_documents(
        project_id=project_id,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=Document)
async def get_document(
    document_id: str,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Document:
    """Get document details by ID."""
    service = DocumentService(db)
    document = await service.get_document(document_id)
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    
    return document


@router.patch("/{document_id}", response_model=Document)
async def update_document(
    document_id: str,
    document_update: DocumentUpdate,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
) -> Document:
    """Update document details."""
    service = DocumentService(db)
    
    document = await service.update_document(document_id, document_update)
    
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    
    return document


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: str,
    current_user: AuthUser = Depends(get_user),
    db: Client = Depends(get_db),
):
    """Delete a document."""
    service = DocumentService(db)

    document = await service.get_document(document_id)
    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    if not document.uploaded_by or document.uploaded_by != current_user.user_id:
        logger.warning(
            "document_delete_forbidden",
            document_id=document_id,
            user_id=current_user.user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the uploader can delete this document",
        )
    
    try:
        success = await service.delete_document(document_id)
    except StorageCleanupError as exc:
        logger.error(
            "document_delete_storage_cleanup_failed",
            error=str(exc),
            document_id=document_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document files could not be removed; the document record was retained",
        ) from exc
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )

    logger.info(
        "document_deleted",
        document_id=document_id,
        user_id=current_user.user_id,
    )
    
    return None
