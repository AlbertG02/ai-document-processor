import io
import logging
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pydantic import BaseModel
from storage3.exceptions import StorageApiError
from supabase import Client

from app.core.supabase import get_supabase_client
from app.dependencies.auth import get_current_user

router = APIRouter(tags=["documents"])
logger = logging.getLogger(__name__)

_supabase = get_supabase_client()

_ALLOWED_MIME_TYPES = frozenset({
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
})

_STORAGE_BUCKET = "documents"


# ---------- models ----------


class DocumentSummary(BaseModel):
    id: str
    file_name: str
    status: str
    created_at: datetime
    document_type: str | None = None
    line_item_count: int = 0
    supplier_name: str | None = None


class UploadResponse(BaseModel):
    id: str
    file_name: str
    file_path: str
    mime_type: str
    file_size: int
    document_type: str
    status: str
    created_at: datetime


class BatchUploadResult(BaseModel):
    filename: str
    document_id: str | None
    status: str  # "uploaded" | "error"
    error: str | None


class ExportBatchRequest(BaseModel):
    rows: list[dict]
    filename: str = "spear_docs_export"
    columns: list[dict] | None = None


# ---------- export helpers ----------

# Maps canonical field keys to legacy names that may still exist in older DB rows.
_FIELD_FALLBACKS: dict[str, list[str]] = {
    "country_of_origin":  ["origin"],
    "extended_price":     ["total_price"],
    "part_number":        ["part_no"],
    "net_weight":         ["net_wt", "netWeight", "nw", "peso_neto"],
    "gross_weight":       ["gross_wt", "grossWeight", "gw", "peso_bruto"],
    "total_gross_weight": ["total_gross_wt", "totalGrossWeight"],
}


def _get_cell_value(row: dict, key: str):
    """Return the cell value for *key* from *row*, trying legacy field names on miss."""
    value = row.get(key)
    if value is None and key in _FIELD_FALLBACKS:
        for fallback in _FIELD_FALLBACKS[key]:
            value = row.get(fallback)
            if value is not None:
                break
    return value if value is not None else ""


# ---------- export constants ----------

_EXPORT_COLUMNS: list[tuple[str, str]] = [
    ("Commercial Invoice",  "invoice_filename"),
    ("PO Number",          "po_number"),
    ("Description",        "description"),
    ("QTY",                "qty"),
    ("Unit",               "unit"),
    ("Unit Price",         "unit_price"),
    ("Total Price",        "total_price"),
    ("HTS Code",           "hts_code"),
    ("Country of Origin",  "country_of_origin"),
]

_HEADER_FILL  = PatternFill("solid", fgColor="1F3864")
_HEADER_FONT  = Font(bold=True, color="FFFFFF")
_FILL_WHITE   = PatternFill("solid", fgColor="FFFFFF")
_FILL_GRAY    = PatternFill("solid", fgColor="F2F2F2")
_LEFT_ALIGN   = Alignment(horizontal="left", vertical="center", wrap_text=False)
_MAX_COL_WIDTH = 50


# ---------- helpers ----------


async def _upload_single_file(
    file: UploadFile,
    user,
    supabase: Client,
    document_type: str = "single",
) -> UploadResponse:
    """Upload one file and return its UploadResponse. Raises HTTPException on failure."""
    if not file or not file.filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No file provided")

    if file.content_type not in _ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type: {file.content_type}",
        )

    file_bytes = await file.read()

    document_id = str(uuid.uuid4())
    storage_path = f"{user.id}/{document_id}/{file.filename}"

    try:
        supabase.storage.from_(_STORAGE_BUCKET).upload(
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
        supabase.table("documents")
        .insert(
            {
                "id": document_id,
                "user_id": user.id,
                "file_name": file.filename,
                "file_path": storage_path,
                "mime_type": file.content_type,
                "file_size": len(file_bytes),
                "document_type": document_type,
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


# ---------- routes ----------


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(
    current_user=Depends(get_current_user),
    limit: int = Query(default=10, ge=1, le=50),
    type: str | None = Query(default=None),
):
    # 1. Fetch documents
    query = (
        _supabase.table("documents")
        .select("id, file_name, status, created_at, document_type")
        .eq("user_id", current_user.id)
        .order("created_at", desc=True)
        .limit(limit)
    )
    if type is not None:
        query = query.eq("document_type", type)

    doc_response = query.execute()
    if doc_response.data is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to fetch documents",
        )

    documents = doc_response.data
    if not documents:
        return []

    doc_ids = [d["id"] for d in documents]

    # 2. Batch-fetch extractions (one query for all documents)
    ext_response = (
        _supabase.table("document_extractions")
        .select("document_id, extracted_json, reviewed_json")
        .in_("document_id", doc_ids)
        .execute()
    )
    extraction_map: dict[str, dict] = {
        row["document_id"]: row
        for row in (ext_response.data or [])
    }

    # 3. Batch-fetch supplier profiles where sample_document_id is in our set
    profile_response = (
        _supabase.table("supplier_profiles")
        .select("sample_document_id, supplier_name")
        .eq("user_id", current_user.id)
        .in_("sample_document_id", doc_ids)
        .execute()
    )
    supplier_map: dict[str, str] = {
        row["sample_document_id"]: row["supplier_name"]
        for row in (profile_response.data or [])
        if row.get("sample_document_id")
    }

    # 4. Assemble enriched results
    results: list[DocumentSummary] = []
    for doc in documents:
        doc_id = doc["id"]
        ext = extraction_map.get(doc_id)

        line_item_count = 0
        supplier_name: str | None = supplier_map.get(doc_id)

        if ext:
            # Prefer reviewed data for an accurate count
            data_raw = ext.get("reviewed_json") or ext.get("extracted_json") or {}
            data: dict = data_raw if isinstance(data_raw, dict) else {}
            line_items = data.get("line_items", [])
            line_item_count = len(line_items) if isinstance(line_items, list) else 0

            # Fall back to the extracted exporter name when no profile link exists
            if supplier_name is None:
                supplier_name = data.get("exporter") or None

        results.append(
            DocumentSummary(
                id=doc_id,
                file_name=doc["file_name"],
                status=doc["status"],
                created_at=doc["created_at"],
                document_type=doc.get("document_type"),
                line_item_count=line_item_count,
                supplier_name=supplier_name,
            )
        )

    return results


@router.post("/documents/upload", response_model=UploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
):
    return await _upload_single_file(file, current_user, _supabase)


@router.post("/documents/upload-batch", response_model=list[BatchUploadResult])
async def upload_documents_batch(
    files: list[UploadFile] = File(...),
    current_user=Depends(get_current_user),
):
    results: list[BatchUploadResult] = []

    for file in files:
        filename = file.filename or "(unknown)"
        try:
            uploaded = await _upload_single_file(file, current_user, _supabase, document_type="batch")
            results.append(
                BatchUploadResult(
                    filename=filename,
                    document_id=uploaded.id,
                    status="uploaded",
                    error=None,
                )
            )
        except HTTPException as exc:
            results.append(
                BatchUploadResult(
                    filename=filename,
                    document_id=None,
                    status="error",
                    error=exc.detail,
                )
            )
        except Exception as exc:
            results.append(
                BatchUploadResult(
                    filename=filename,
                    document_id=None,
                    status="error",
                    error=str(exc),
                )
            )

    return results


@router.post("/documents/export-batch")
def export_batch(
    body: ExportBatchRequest,
    _current_user=Depends(get_current_user),
):
    # Resolve which (label, key) pairs to use.
    if body.columns:
        active_columns: list[tuple[str, str]] = [
            (col["label"], col["key"]) for col in body.columns
        ]
    else:
        active_columns = _EXPORT_COLUMNS

    wb = Workbook()
    ws = wb.active
    ws.title = "Line Items"

    headers = [h for h, _ in active_columns]
    ws.append(headers)

    # Style header row and track max column widths starting from header lengths.
    col_widths = [len(h) for h in headers]
    for col_idx in range(1, len(active_columns) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _LEFT_ALIGN

    logger.info("[export] first row keys: %s", list(body.rows[0].keys()) if body.rows else "no rows")

    # Data rows
    for row_num, row in enumerate(body.rows, start=2):
        values: list = [
            Path(v).stem if (field == "invoice_filename" and isinstance(v := _get_cell_value(row, field), str)) else _get_cell_value(row, field)
            for _, field in active_columns
        ]
        ws.append(values)

        fill = _FILL_WHITE if row_num % 2 == 0 else _FILL_GRAY
        for col_idx, (value, _) in enumerate(zip(values, active_columns), 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.fill = fill
            cell.alignment = _LEFT_ALIGN

            # Track longest value for column auto-width
            cell_len = len(str(value)) if value is not None else 0
            if cell_len > col_widths[col_idx - 1]:
                col_widths[col_idx - 1] = cell_len

    # Apply column widths
    for col_idx, width in enumerate(col_widths, 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = min(width + 2, _MAX_COL_WIDTH)

    ws.freeze_panes = "A2"

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    safe_name = body.filename.replace('"', "")
    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.xlsx"'},
    )
