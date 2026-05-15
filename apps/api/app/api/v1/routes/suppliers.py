from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from app.core.supabase import get_supabase_client
from app.dependencies.auth import get_current_user

router = APIRouter(tags=["suppliers"])

_SELECT_COLS = (
    "id, supplier_name, detection_signatures, format_notes, "
    "hts_location, description_style, description_language, "
    "qty_unit_merged, ship_to_field, ship_to_field_name, "
    "weight_per_line, has_line_numbers, "
    "hts_format_example, hts_needs_country_strip, hts_needs_formatting, "
    "extraction_fields, "
    "sample_document_id, created_at, updated_at"
)


class SupplierProfileUpdate(BaseModel):
    supplier_name: str
    detection_signatures: list[str] = []
    hts_location: str | None = None
    description_language: str | None = None
    qty_unit_merged: bool | None = None
    ship_to_field_name: str | None = None
    weight_per_line: bool | None = None
    has_line_numbers: bool | None = None
    format_notes: str | None = None
    extraction_fields: list[str] | None = None


@router.get("/suppliers")
def list_supplier_profiles(
    user=Depends(get_current_user),
    supabase=Depends(get_supabase_client),
):
    response = (
        supabase.table("supplier_profiles")
        .select(_SELECT_COLS)
        .eq("user_id", user.id)
        .order("supplier_name")
        .execute()
    )
    return response.data or []


@router.put("/suppliers/{profile_id}")
def update_supplier_profile(
    profile_id: str,
    body: SupplierProfileUpdate,
    user=Depends(get_current_user),
    supabase=Depends(get_supabase_client),
):
    existing = (
        supabase.table("supplier_profiles")
        .select("id, user_id")
        .eq("id", profile_id)
        .eq("user_id", user.id)
        .maybe_single()
        .execute()
    )
    if not existing.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")

    payload = {
        "supplier_name": body.supplier_name,
        "detection_signatures": body.detection_signatures,
        "hts_location": body.hts_location,
        "description_language": body.description_language,
        "qty_unit_merged": body.qty_unit_merged,
        "ship_to_field_name": body.ship_to_field_name,
        "weight_per_line": body.weight_per_line,
        "has_line_numbers": body.has_line_numbers,
        "format_notes": body.format_notes,
        "extraction_fields": body.extraction_fields,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    (
        supabase.table("supplier_profiles")
        .update(payload)
        .eq("id", profile_id)
        .eq("user_id", user.id)
        .execute()
    )

    updated = (
        supabase.table("supplier_profiles")
        .select(_SELECT_COLS)
        .eq("id", profile_id)
        .maybe_single()
        .execute()
    )

    if not updated.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Update failed")

    return updated.data


@router.delete("/suppliers/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_supplier_profile(
    profile_id: str,
    user=Depends(get_current_user),
    supabase=Depends(get_supabase_client),
):
    existing = (
        supabase.table("supplier_profiles")
        .select("id, user_id")
        .eq("id", profile_id)
        .eq("user_id", user.id)
        .maybe_single()
        .execute()
    )
    if not existing.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")

    supabase.table("supplier_profiles").delete().eq("id", profile_id).eq("user_id", user.id).execute()
