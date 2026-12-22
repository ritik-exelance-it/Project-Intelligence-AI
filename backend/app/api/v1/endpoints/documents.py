"""Document management endpoints."""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Form
from supabase import Client

from app.api.deps import get_db, get_user
from app.core.security import AuthUser
from app.core.config import settings
from app.models.document import Document, DocumentCreate, DocumentUpdate
from app.services.document_service import DocumentService
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


@router.post("/upload", response_model=Document, status_code=status.HTTP_201_CREATED)
async def upload_document(
    project_id: str = Form(...),
    title: str = Form(...),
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
    
    # Validate file extension
    if not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Filename is required",
        )
    
    file_extension = f".{file.filename.split('.')[-1].lower()}" if "." in file.filename else ""
    if file_extension not in settings.allowed_extensions_list:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type '{file_extension}' is not supported. Allowed: {', '.join(settings.allowed_extensions_list)}",
        )
    
    # Read file content
    file_content = await file.read()
    file_size = len(file_content)
    
    # Validate file size
    if file_size > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds maximum allowed size of {settings.MAX_FILE_SIZE_MB}MB",
        )
    
    # Compute file hash
    file_hash = service.compute_file_hash(file_content)
    
    # Create document record
    document_create = DocumentCreate(
        project_id=project_id,
        title=title,
        description=description,
    )
    document = await service.create_document(document_create, current_user.user_id)
    
    try:
        # Upload file to storage
        storage_path = await service.upload_file_to_storage(
            file_content,
            file.filename,
            file.content_type or "application/octet-stream",
            document.id,
        )
        
        # Create document version
        await service.create_document_version(
            document_id=document.id,
            filename=file.filename,
            storage_path=storage_path,
            mime_type=file.content_type or "application/octet-stream",
            file_size=file_size,
            sha256_hash=file_hash,
        )
        
        # Get updated document
        updated_document = await service.get_document(document.id)
        
        logger.info(
            "document_uploaded",
            document_id=document.id,
            filename=file.filename,
            size=file_size,
            user_id=current_user.user_id,
        )
        
        return updated_document or document
        
    except Exception as e:
        # Clean up document if upload fails
        await service.delete_document(document.id)
        logger.error("document_upload_failed", error=str(e), document_id=document.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to upload document",
        )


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
    
    success = await service.delete_document(document_id)
    
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found",
        )
    
    return None
