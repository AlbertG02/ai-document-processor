import logging

from fastapi import APIRouter, Depends, status

from app.core.supabase import get_supabase_client
from app.dependencies.auth import get_current_user

router = APIRouter(tags=["batches"])
logger = logging.getLogger(__name__)


@router.get("/batches/history", status_code=status.HTTP_200_OK)
def get_batch_history(
    user=Depends(get_current_user),
    supabase=Depends(get_supabase_client),
):
    response = (
        supabase.table("batch_sessions")
        .select(
            "id, created_at, document_ids, "
            "total_documents, total_line_items, warning_count"
        )
        .eq("user_id", user.id)
        .order("created_at", desc=True)
        .limit(20)
        .execute()
    )
    return response.data or []
