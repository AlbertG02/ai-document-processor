import uuid
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from datetime import datetime
from supabase import create_client
from storage3.exceptions import StorageApiError
from app.core.config import settings
from app.dependencies.auth import get_current_user

router = APIRouter(tags=["documents"])

_supabase = create_client(settings.supabase_url, settings.supabase_service_role_key)

_ALLOWED_MIME_TYPES = frozenset({
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
})

_STORAGE_BUCKET = "documents"


class DocumentSummary(BaseModel):
    id: str
    file_name: str
    status: str
    created_at: datetime


class UploadResponse(BaseModel):
    id: str
    file_name: str
    file_path: str
    mime_type: str
    file_size: int
    document_type: str
    status: str
    created_at: datetime


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(current_user=Depends(get_current_user)):
    response = (
        _supabase.table("documents")
        .select("id, file_name, status, created_at")
        .eq("user_id", current_user.id)
        .order("created_at", desc=True)
        .execute()
    )

    if response.data is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to fetch documents")

    return response.data


@router.post("/documents/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
):
    if not file or not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No file provided")

    if file.content_type not in _ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: {file.content_type}",
        )

    file_bytes = await file.read()

    document_id = str(uuid.uuid4())
    storage_path = f"{current_user.id}/{document_id}/{file.filename}"

    try:
        _supabase.storage.from_(_STORAGE_BUCKET).upload(
            storage_path,
            file_bytes,
            {"content-type": file.content_type, "upsert": "false"},
        )
    except StorageApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Storage upload failed: {exc.message}",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Storage upload failed: {exc}",
        )

    insert_response = (
        _supabase.table("documents")
        .insert(
            {
                "id": document_id,
                "user_id": current_user.id,
                "file_name": file.filename,
                "file_path": storage_path,
                "mime_type": file.content_type,
                "file_size": len(file_bytes),
                "document_type": "unknown",
                "status": "uploaded",
            }
        )
        .execute()
    )

    if not insert_response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Document uploaded to storage but database insert returned no data",
        )

    row = insert_response.data[0]
    return UploadResponse(
        id=row["id"],
        file_name=row["file_name"],
        file_path=row["file_path"],
        mime_type=row["mime_type"],
        file_size=row["file_size"],
        document_type=row["document_type"],
        status=row["status"],
        created_at=row["created_at"],
    )
