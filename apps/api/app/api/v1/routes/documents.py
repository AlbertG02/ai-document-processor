from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from datetime import datetime
from supabase import create_client
from app.core.config import settings
from app.dependencies.auth import get_current_user

router = APIRouter(tags=["documents"])

_supabase = create_client(settings.supabase_url, settings.supabase_service_role_key)


class DocumentSummary(BaseModel):
    id: str
    file_name: str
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
