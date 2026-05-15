"""
Supplier profile detection and persistence.

A supplier profile captures recurring format characteristics of a specific
supplier's commercial invoices so the extraction pipeline can apply
supplier-specific hints on subsequent documents.

Detection works by scanning raw document text for signature strings that
uniquely identify the supplier (e.g. their legal name, invoice template text,
or any other stable identifying phrase).
"""

import json
import logging

from openai import OpenAI

from app.core.config import settings

logger = logging.getLogger(__name__)

_openai = OpenAI(api_key=settings.openai_api_key)
_DETECTION_MODEL = "gpt-4o-mini"

_FORMAT_DETECTION_SYSTEM = (
    "You are an expert at analyzing commercial invoice formats used in "
    "import/export workflows. Identify the supplier and capture anything "
    "unusual about this invoice's format. Return ONLY valid JSON, no explanation."
)

_FORMAT_DETECTION_USER_TEMPLATE = """\
Analyze this commercial invoice header and identify the supplier.
Return a JSON object with:

{{
  "supplier_name": "exact company name from the invoice",
  "detection_signatures": [
    "2 to 4 unique strings that only appear on this supplier's invoices",
    "prefer RFC numbers, registration numbers, or unique company codes",
    "e.g. RFC: ADO990223JT0 or CMO980416B80"
  ],
  "quirks": "describe anything unusual about this invoice format that a general extraction might miss. For example: HTS codes have country prefixes, weights are only in footer, descriptions are bilingual with English in parentheses, line items span multiple rows, etc.",
  "weight_per_line": true or false,
  "hts_has_country_prefix": true or false,
  "description_language": "english_only | bilingual_parens | bilingual_rows | spanish_only"
}}

Focus on what makes this supplier DIFFERENT from a standard invoice.
Return only JSON.

INVOICE TEXT (first 2000 chars):
{text}
"""


# ---------- public API ----------


async def ai_detect_supplier_format(raw_text: str, openai_client) -> dict:
    """
    Sends the first ~3000 characters of the invoice to the AI and asks it
    to detect the format.  Returns a structured profile dict.

    On any failure (network error, non-JSON response, missing required field)
    returns a minimal dict with ``supplier_name`` set to ``"Unknown"``.
    """
    user_message = _FORMAT_DETECTION_USER_TEMPLATE.format(text=raw_text[:2000])

    try:
        completion = openai_client.chat.completions.create(
            model=_DETECTION_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": _FORMAT_DETECTION_SYSTEM},
                {"role": "user",   "content": user_message},
            ],
        )
        profile: dict = json.loads(completion.choices[0].message.content)
    except Exception:
        logger.exception("ai_detect_supplier_format: OpenAI call or JSON parse failed")
        return {"supplier_name": "Unknown"}

    if not profile.get("supplier_name"):
        profile["supplier_name"] = "Unknown"

    return profile


async def get_supplier_profile(
    raw_text: str,
    user_id: str,
    supabase,
) -> dict | None:
    """
    Load all supplier profiles for *user_id* and return the first one whose
    detection_signatures all appear in *raw_text* (case-insensitive substring
    match).  Returns ``None`` when no profile matches.
    """
    response = (
        supabase.table("supplier_profiles")
        .select(
            "id, supplier_name, detection_signatures, format_notes, "
            "hts_location, description_style, ship_to_field, sample_document_id, "
            "extraction_fields"
        )
        .eq("user_id", user_id)
        .execute()
    )

    profiles: list[dict] = response.data or []
    if not profiles:
        return None

    text_lower = raw_text.lower()
    for profile in profiles:
        signatures: list[str] = profile.get("detection_signatures") or []
        if not signatures:
            continue
        if all(sig.lower() in text_lower for sig in signatures):
            logger.debug(
                "Matched supplier profile %r for user %s",
                profile["supplier_name"],
                user_id,
            )
            return profile

    return None


async def save_supplier_profile(
    profile: dict,
    user_id: str,
    supabase,
) -> dict:
    """
    Upsert *profile* for *user_id*, keyed on ``supplier_name``.
    Returns the persisted profile dict as stored in the database.
    """
    payload = {
        "user_id": user_id,
        "supplier_name": profile["supplier_name"],
        "detection_signatures": profile.get("detection_signatures") or [],
        # AI now returns "quirks"; persist it as format_notes
        "format_notes": profile.get("quirks") or profile.get("format_notes"),
        "description_language": profile.get("description_language"),
        "weight_per_line": profile.get("weight_per_line"),
        # AI now returns hts_has_country_prefix; map to the existing DB column
        "hts_needs_country_strip": profile.get("hts_has_country_prefix"),
        "sample_document_id": profile.get("sample_document_id"),
    }

    response = (
        supabase.table("supplier_profiles")
        .upsert(payload, on_conflict="user_id,supplier_name")
        .execute()
    )

    saved: list[dict] = response.data or []
    if not saved:
        logger.warning(
            "Upsert of supplier profile %r returned no data", profile["supplier_name"]
        )
        return payload

    logger.debug("Saved supplier profile %r for user %s", saved[0]["supplier_name"], user_id)
    return saved[0]


async def detect_and_learn_supplier(
    raw_text: str,
    user_id: str,
    supabase,
) -> dict:
    """
    1. Check whether an existing profile matches *raw_text*.
    2. If not, ask the AI to detect the supplier format from the document text.
    3. Persist the newly detected profile so it is available for future documents.
    4. Return the profile (existing or newly learned).
    """
    # --- Step 1: try to match an existing profile ---
    existing = await get_supplier_profile(raw_text, user_id, supabase)
    if existing is not None:
        return {**existing, "_is_new": False}

    # --- Step 2: ask the AI to detect the supplier format ---
    logger.debug("No existing profile matched; running AI detection for user %s", user_id)
    detected = await ai_detect_supplier_format(raw_text, _openai)

    # If detection failed entirely, return the stub without persisting junk data.
    if detected.get("supplier_name") == "Unknown" and not detected.get("detection_signatures"):
        return {**detected, "_is_new": False}

    # --- Step 3: persist the newly detected profile ---
    saved = await save_supplier_profile(detected, user_id, supabase)

    return {**saved, "_is_new": True}
