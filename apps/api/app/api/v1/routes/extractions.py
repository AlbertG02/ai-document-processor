import io
import json
import logging
import re
from collections.abc import AsyncGenerator

logger = logging.getLogger(__name__)

import pdfplumber
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from openai import OpenAI
from pydantic import BaseModel
from supabase import Client

from app.core.config import settings
from app.core.supabase import get_supabase_client
from app.dependencies.auth import get_current_user
from app.extraction.prompts import build_extraction_prompt
from app.extraction.supplier_profiles import detect_and_learn_supplier

router = APIRouter(tags=["extractions"])

_supabase = get_supabase_client()
_openai = OpenAI(api_key=settings.openai_api_key)

_STORAGE_BUCKET = "documents"
_EXTRACTION_MODEL = "gpt-4o"


# ---------- models ----------


class ExtractionResponse(BaseModel):
    document_id: str
    status: str
    data: dict
    supplier_name: str | None = None
    supplier_profile_id: str | None = None
    is_new_supplier: bool | None = None


class ReviewRequest(BaseModel):
    reviewed_json: dict


class ReviewResponse(BaseModel):
    document_id: str
    status: str


class BatchExtractRequest(BaseModel):
    document_ids: list[str]


# ---------- flattening ----------


_HEADER_FIELDS = (
    "invoice_number",
    "invoice_date",
    "ship_to_name",
    "ship_to_address",
    "ship_to_city",
    "ship_to_state",
    "scac",
    "entry",
    "seal",
    "pedimento",
    "purchase_order_number",
    "total_invoice_value",
    "total_gross_weight",
    "total_qty",
    "total_weight_kgs",
    "total_pieces",
    "currency",
)


def flatten_extraction_to_rows(extracted_json: dict) -> list[dict]:
    """
    Flattens nested extraction JSON into a list of row dicts.
    Header fields are copied onto every line item row so the review
    table can display them without a separate header lookup.
    """
    if not isinstance(extracted_json, dict):
        return extracted_json if isinstance(extracted_json, list) else []

    header_fields = {field: extracted_json.get(field) for field in _HEADER_FIELDS}

    rows = []
    for i, item in enumerate(extracted_json.get("line_items", [])):
        row: dict = {}
        row.update(header_fields)
        row.update(item)
        row["row_index"] = i
        rows.append(row)

    return rows


# ---------- core extraction helper ----------


async def _extract_single_document(
    document_id: str,
    user,
    supabase: Client,
) -> tuple[dict, str, int, dict]:
    """
    Runs the full extraction pipeline for one document.

    Returns (extracted_json, file_name, line_item_count, supplier_profile).
    Raises HTTPException on any failure.
    """
    doc_response = (
        supabase.table("documents")
        .select("id, file_name, file_path, mime_type")
        .eq("id", document_id)
        .eq("user_id", user.id)
        .limit(1)
        .execute()
    )

    if not doc_response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    doc = doc_response.data[0]
    file_name: str = doc["file_name"]
    mime_type: str = doc["mime_type"]

    if mime_type == "application/pdf":
        file_bytes = supabase.storage.from_(_STORAGE_BUCKET).download(doc["file_path"])
        raw_text = _extract_text_from_pdf(file_bytes)
        if not raw_text.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Could not extract text from PDF",
            )
        text = _preprocess_text(raw_text)
    elif mime_type.startswith("image/"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Image extraction is not supported yet",
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type: {mime_type}",
        )

    # Detect (or learn) the supplier format from the raw text.
    profile = await detect_and_learn_supplier(raw_text, user.id, supabase)

    system_prompt, user_prompt = build_extraction_prompt(supplier_profile=profile)

    extracted_json = _call_openai(text, system_prompt, user_prompt)
    extracted_json = _normalize_extraction(extracted_json)

    # Flatten: stamp header fields onto every line item row before persisting.
    flattened = flatten_extraction_to_rows(extracted_json)
    for row in flattened:
        row["invoice_filename"] = file_name

    logger.info(
        "[flatten] first row keys: %s",
        list(flattened[0].keys()) if flattened else "empty",
    )

    _upsert_extraction(document_id, flattened, supabase)

    supabase.table("documents").update({
        "status": "needs_review",
        "supplier_name": profile.get("supplier_name"),
    }).eq("id", document_id).execute()

    # Back-fill sample_document_id on newly created profiles so there is a
    # permanent reference to the invoice that taught the system this format.
    if profile.get("_is_new") and profile.get("id"):
        supabase.table("supplier_profiles").update(
            {"sample_document_id": document_id}
        ).eq("id", profile["id"]).execute()

    line_item_count = len(flattened)

    return extracted_json, file_name, line_item_count, profile


# ---------- routes ----------


@router.post(
    "/documents/{document_id}/extract",
    response_model=ExtractionResponse,
    status_code=status.HTTP_200_OK,
)
async def extract_document(
    document_id: str,
    current_user=Depends(get_current_user),
):
    extracted_json, _, _, profile = await _extract_single_document(
        document_id, current_user, _supabase
    )
    return ExtractionResponse(
        document_id=document_id,
        status="needs_review",
        data=extracted_json,
        supplier_name=profile.get("supplier_name"),
        supplier_profile_id=profile.get("id"),
        is_new_supplier=profile.get("_is_new"),
    )


@router.get("/documents/consolidated-rows", status_code=status.HTTP_200_OK)
def get_consolidated_rows(
    document_ids: str,
    current_user=Depends(get_current_user),
):
    ids = [d.strip() for d in document_ids.split(",") if d.strip()]
    if not ids:
        return {"rows": [], "supplier_map": {}}

    # Verify ownership and collect filenames + supplier names in one query.
    docs_response = (
        _supabase.table("documents")
        .select("id, file_name, supplier_name")
        .in_("id", ids)
        .eq("user_id", current_user.id)
        .execute()
    )

    if not docs_response.data:
        return {"rows": [], "supplier_map": {}}

    filename_map: dict[str, str] = {row["id"]: row["file_name"] for row in docs_response.data}
    supplier_name_per_doc: dict[str, str | None] = {
        row["id"]: row.get("supplier_name") for row in docs_response.data
    }
    owned_ids = list(filename_map.keys())
    id_order: dict[str, int] = {doc_id: i for i, doc_id in enumerate(ids)}

    extractions_response = (
        _supabase.table("document_extractions")
        .select("document_id, extracted_json, reviewed_json")
        .in_("document_id", owned_ids)
        .execute()
    )

    # Build (sort_key, row_index, enriched_item) tuples to preserve intra-document order.
    keyed_rows: list[tuple[int, int, dict]] = []
    for extraction in extractions_response.data:
        doc_id: str = extraction["document_id"]
        raw = extraction["reviewed_json"] or extraction["extracted_json"]
        filename = filename_map.get(doc_id, "")

        # Normalise to a flat list regardless of which storage format is present.
        if isinstance(raw, dict) and "line_items" in raw:
            # Legacy nested format — flatten on the fly.
            doc_rows: list[dict] = flatten_extraction_to_rows(raw)
        elif isinstance(raw, list):
            # Already flat (new format).
            doc_rows = raw
        else:
            continue

        for row_idx, item in enumerate(doc_rows):
            if not isinstance(item, dict):
                continue
            enriched = {**item, "document_id": doc_id, "invoice_filename": filename}
            # Remap legacy 'origin' key saved before the field rename.
            if "origin" in enriched:
                enriched.setdefault("country_of_origin", enriched.pop("origin"))
            elif "country_of_origin" not in enriched:
                enriched["country_of_origin"] = None
            keyed_rows.append((id_order.get(doc_id, len(ids)), row_idx, enriched))

    keyed_rows.sort(key=lambda t: (t[0], t[1]))

    # Build supplier_map: look up extraction_fields for each matched supplier.
    unique_supplier_names = list({
        s for s in supplier_name_per_doc.values() if s
    })
    profiles_by_name: dict[str, list | None] = {}
    if unique_supplier_names:
        profile_response = (
            _supabase.table("supplier_profiles")
            .select("supplier_name, extraction_fields")
            .eq("user_id", current_user.id)
            .in_("supplier_name", unique_supplier_names)
            .execute()
        )
        profiles_by_name = {
            p["supplier_name"]: p.get("extraction_fields")
            for p in (profile_response.data or [])
        }

    supplier_map: dict[str, dict] = {}
    for doc_id, file_name in filename_map.items():
        sname = supplier_name_per_doc.get(doc_id)
        if sname:
            supplier_map[file_name] = {
                "supplier_name": sname,
                "extraction_fields": profiles_by_name.get(sname),
            }

    return {"rows": [t[2] for t in keyed_rows], "supplier_map": supplier_map}


@router.post(
    "/documents/extract-batch",
    status_code=status.HTTP_200_OK,
)
async def extract_batch(
    body: BatchExtractRequest,
    current_user=Depends(get_current_user),
):
    async def _event_stream() -> AsyncGenerator[str, None]:
        total_line_items = 0
        successful_ids: list[str] = []

        for doc_id in body.document_ids:
            # Fetch filename upfront so we can emit "extracting" before the heavy work.
            meta = (
                _supabase.table("documents")
                .select("file_name")
                .eq("id", doc_id)
                .eq("user_id", current_user.id)
                .limit(1)
                .execute()
            )
            filename = meta.data[0]["file_name"] if meta.data else doc_id

            yield f"data: {json.dumps({'document_id': doc_id, 'status': 'extracting', 'filename': filename})}\n\n"

            try:
                _, _, line_item_count, profile = await _extract_single_document(doc_id, current_user, _supabase)
                total_line_items += line_item_count
                successful_ids.append(doc_id)
                yield f"data: {json.dumps({'document_id': doc_id, 'status': 'done', 'line_item_count': line_item_count, 'supplier_name': profile.get('supplier_name'), 'supplier_extraction_fields': profile.get('extraction_fields')})}\n\n"
            except HTTPException as exc:
                yield f"data: {json.dumps({'document_id': doc_id, 'status': 'error', 'error': exc.detail})}\n\n"
            except Exception as exc:
                yield f"data: {json.dumps({'document_id': doc_id, 'status': 'error', 'error': str(exc)})}\n\n"

        # Persist the batch session before the final event so it is saved
        # even if the client disconnects immediately on "complete".
        if successful_ids:
            try:
                _supabase.table("batch_sessions").insert({
                    "user_id": current_user.id,
                    "document_ids": successful_ids,
                    "total_documents": len(successful_ids),
                    "total_line_items": total_line_items,
                    "warning_count": 0,
                }).execute()
            except Exception as exc:
                logger.warning("Failed to save batch session: %s", exc)

        yield f"data: {json.dumps({'status': 'complete', 'total_documents': len(body.document_ids), 'total_line_items': total_line_items})}\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")


@router.put(
    "/documents/{document_id}/review",
    response_model=ReviewResponse,
    status_code=status.HTTP_200_OK,
)
async def save_review(
    document_id: str,
    body: ReviewRequest,
    current_user=Depends(get_current_user),
):
    doc_response = (
        _supabase.table("documents")
        .select("id")
        .eq("id", document_id)
        .eq("user_id", current_user.id)
        .limit(1)
        .execute()
    )

    if not doc_response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    _save_reviewed_json(document_id, body.reviewed_json)

    _supabase.table("documents").update({"status": "reviewed"}).eq("id", document_id).execute()

    return ReviewResponse(document_id=document_id, status="reviewed")


# ---------- pdf text extraction ----------


def _extract_text_from_pdf(file_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n".join(text_parts)


# ---------- text preprocessing ----------

# "Page 1" / "Page 1 of 5" (case-insensitive)
_RE_PAGE_LABEL = re.compile(r"^\s*[Pp][Aa][Gg][Ee]\s+\d+(\s+[Oo][Ff]\s+\d+)?\s*$")

# "Continued", "Continued...", "Continued on next page"
_RE_CONTINUED = re.compile(
    r"^\s*[Cc]ontinued\.{0,3}(\s+[Oo]n\s+(next|following)\s+[Pp]age\.?)?\s*$"
)

# Pure decorative separator lines (3+ dashes, underscores, or equals signs, nothing else)
_RE_SEPARATOR = re.compile(r"^\s*[-_=]{3,}\s*$")

# Standalone document-level summary lines: label + optional currency symbol + number only.
# Tight pattern — only matches when nothing else is on the line.
# Examples matched: "Subtotal: 1,234.56"  "Grand Total USD 5,000.00"  "Total Due: $500"
# Examples NOT matched: "Total Extended Price" (no trailing number)  "10 EA Total Widget" (has other text)
_RE_SUMMARY_TOTAL = re.compile(
    r"^\s*(Sub-?[Tt]otal|[Gg]rand\s+[Tt]otal|[Tt]otal\s+[Dd]ue|[Tt]otal\s+[Aa]mount)"
    r"[:\s]+[\$€£]?[\d,]+\.?\d*\s*([A-Z]{3})?\s*$"
)


def _preprocess_text(text: str) -> str:
    lines = text.splitlines()
    cleaned: list[str] = []
    prev_blank = False

    for line in lines:
        if _RE_PAGE_LABEL.match(line):
            continue
        if _RE_CONTINUED.match(line):
            continue
        if _RE_SEPARATOR.match(line):
            continue
        if _RE_SUMMARY_TOTAL.match(line):
            continue

        # Collapse consecutive blank lines to a single blank line
        if not line.strip():
            if not prev_blank:
                cleaned.append(line)
            prev_blank = True
        else:
            cleaned.append(line)
            prev_blank = False

    return "\n".join(cleaned)


# ---------- openai call ----------


def _call_openai(text: str, system_prompt: str, user_prompt: str) -> dict:
    completion = _openai.chat.completions.create(
        model=_EXTRACTION_MODEL,
        response_format={"type": "json_object"},
        messages=[
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_prompt + text[:8000],
            },
        ],
    )
    return json.loads(completion.choices[0].message.content)


# ---------- normalization ----------

# Matches a merged qty+unit string like "408EA", "100 PCS", "50PC", "10.5 KG"
_RE_QTY_UNIT = re.compile(r"^(\d+(?:\.\d+)?)\s*([A-Za-z]+)$")

# Maps common freight country names and 3-letter codes to ISO-2
_ORIGIN_MAP: dict[str, str] = {
    "mexico": "MX", "mex": "MX",
    "united states": "US", "usa": "US", "u.s.a.": "US", "u.s.": "US",
    "china": "CN", "chn": "CN", "prc": "CN",
    "canada": "CA", "can": "CA",
    "germany": "DE", "deu": "DE",
    "japan": "JP", "jpn": "JP",
    "south korea": "KR", "korea": "KR", "kor": "KR",
    "taiwan": "TW", "twn": "TW",
    "india": "IN", "ind": "IN",
    "brazil": "BR", "bra": "BR",
    "vietnam": "VN", "viet nam": "VN", "vnm": "VN",
    "thailand": "TH", "tha": "TH",
    "indonesia": "ID", "idn": "ID",
    "malaysia": "MY", "mys": "MY",
    "italy": "IT", "ita": "IT",
    "france": "FR", "fra": "FR",
    "united kingdom": "GB", "uk": "GB", "gbr": "GB",
    "spain": "ES", "esp": "ES",
}


def _normalize_hts(raw: str | None) -> str | None:
    """Normalize to dddd.dd.dddd when there are at least 8 digits available."""
    if not raw:
        return raw
    digits = re.sub(r"[^\d]", "", raw)
    if len(digits) >= 8:
        digits = digits.ljust(10, "0")[:10]
        return f"{digits[:4]}.{digits[4:6]}.{digits[6:]}"
    # Cannot confidently reformat — leave as-is
    return raw


def _normalize_origin(raw: str | None) -> str | None:
    if not raw:
        return raw
    return _ORIGIN_MAP.get(raw.strip().lower(), raw)


def _normalize_qty_unit(item: dict) -> dict:
    """Split a merged qty+unit string (e.g. '408EA') into separate qty and unit fields."""
    qty = item.get("qty")
    unit = item.get("unit")
    if isinstance(qty, str):
        m = _RE_QTY_UNIT.match(qty.strip())
        if m:
            numeric_qty: int | float = (
                float(m.group(1)) if "." in m.group(1) else int(m.group(1))
            )
            if not unit:
                return {**item, "qty": numeric_qty, "unit": m.group(2).upper()}
            return {**item, "qty": numeric_qty}
    return item


def _normalize_extraction(data: dict) -> dict:
    line_items = data.get("line_items")
    if not isinstance(line_items, list):
        return data

    normalized: list[dict] = []
    for item in line_items:
        if not isinstance(item, dict):
            normalized.append(item)
            continue
        item = _normalize_qty_unit(item)
        item = {**item, "hts_code": _normalize_hts(item.get("hts_code"))}
        # Read from either key so old DB records survive a re-extraction.
        raw_origin = item.get("country_of_origin") or item.get("origin")
        item = {k: v for k, v in item.items() if k != "origin"}
        item = {**item, "country_of_origin": _normalize_origin(raw_origin)}
        normalized.append(item)

    return {**data, "line_items": normalized}


# ---------- persistence ----------


def _upsert_extraction(document_id: str, extracted_json: list | dict, supabase: Client) -> None:
    existing = (
        supabase.table("document_extractions")
        .select("id")
        .eq("document_id", document_id)
        .limit(1)
        .execute()
    )

    if existing.data:
        supabase.table("document_extractions").update(
            {"extracted_json": extracted_json, "model_name": _EXTRACTION_MODEL}
        ).eq("document_id", document_id).execute()
    else:
        supabase.table("document_extractions").insert(
            {
                "document_id": document_id,
                "extracted_json": extracted_json,
                "reviewed_json": None,
                "model_name": _EXTRACTION_MODEL,
            }
        ).execute()


def _save_reviewed_json(document_id: str, reviewed_json: dict) -> None:
    existing = (
        _supabase.table("document_extractions")
        .select("id")
        .eq("document_id", document_id)
        .limit(1)
        .execute()
    )

    if existing.data:
        _supabase.table("document_extractions").update(
            {"reviewed_json": reviewed_json}
        ).eq("document_id", document_id).execute()
    else:
        _supabase.table("document_extractions").insert(
            {
                "document_id": document_id,
                "extracted_json": None,
                "reviewed_json": reviewed_json,
            }
        ).execute()
