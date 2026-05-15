"""
Extraction prompt builders.

The main entry point is ``build_extraction_prompt()``.
It returns a ``(system_prompt, user_prompt)`` tuple ready to pass directly
to the OpenAI chat completions API.  The ``user_prompt`` ends with the
literal text ``"INVOICE TEXT:\\n"`` so the caller can append the raw
document text directly.

Example usage::

    system_prompt, user_prompt = build_extraction_prompt()
    full_user_message = user_prompt + document_text[:8000]
"""

# ---------- static prompt ----------

_SYSTEM_PROMPT = """\
You are an expert customs and logistics data extraction system.
You have processed thousands of commercial invoices from hundreds \
of different suppliers across Mexico, the US, and internationally.

You understand that commercial invoices vary enormously in layout, \
language (English, Spanish, bilingual), and field naming conventions.
Your job is to find the data regardless of where it appears or \
what it is called.

You always return valid JSON only. No explanation. No markdown.\
"""

_USER_PROMPT = """\
Extract all data from this commercial invoice.

FIELD MAPPING GUIDE — these fields have many names across suppliers:

invoice_number: 
  Also called: Factura No, Invoice No, Número, 
  Invoice #, Factura

invoice_date:
  Also called: Fecha, Date, Invoice Date

ship_to_name:
  The destination company name.
  Also called: Destino, Ship To, Consignee, 
  Ultimate Consignee, Invoice To, Sold To

ship_to_address:
  Street address of the ship-to party.

ship_to_city:
  City of the ship-to party.

ship_to_state:
  State or region of the ship-to party. 
  Use 2-letter code for US states.

scac:
  Carrier SCAC code. 
  Also called: SCAC, Clave SCAC, Carrier Code.
  Usually 4 letters (e.g. DRAN, CXPJ).

entry:
  US customs entry number.
  Also called: Entry, Entry No, Entrada.

seal:
  Seal or registro number on the shipment.
  Also called: Seal, Sello, Registro/Sello, 
  Seal No, Precinto.

pedimento:
  Mexican customs pedimento number.
  Also called: Pedimento, No. Pedimento, 
  Pedimento No.

purchase_order_number:
  Purchase order reference.
  Also called: PO, PO #, Purchase Order, 
  Orden de Compra, Order No.

total_invoice_value: The grand total value of the entire invoice.

  STEP 1 — Find the printed total first:
  Look for a clearly labeled summary total on the last page.
  Common labels:
    TOTAL (USD)          TOTAL INVOICE VALUE
    GRAND TOTAL          VALOR TOTAL
    INVOICE TOTAL        TOTAL COMERCIAL
    T O T A L            TOTAL AMOUNT DUE
    AMOUNT DUE           IMPORTE TOTAL
    TOTAL VALUE          NET AMOUNT

  STEP 2 — Validate it with the line item math:
  After finding the printed total, verify it roughly matches
  the sum of all extended_price values across all line items.

  Formula: sum(line_item.extended_price for all line items)

  If the printed total is within 1% of the sum: use the
  printed total (it may include rounding differences).

  If the printed total does NOT match the sum AND differs
  by more than 1%: it is likely a subtotal, tax amount,
  or wrong field. Discard it and use the calculated sum
  of extended_price values instead.

  STEP 3 — If no printed total exists:
  Calculate it yourself:
  total_invoice_value = sum of all line item extended_price values
  Round to 2 decimal places.

  RULES:
  - Never return a value that is less than the largest
    single line item extended_price
  - Never return a weight, quantity, or exchange rate
    accidentally — the value must be a dollar/currency amount
    consistent with the sum of line items
  - Strip currency symbols and commas before returning
  - Return as a plain numeric string: '832432.10'
  - Return null only if no line items exist at all

currency:
  Currency code. If $ symbol used, assume USD.
  Also called: Moneda, Currency.

total_gross_weight:
  Total gross weight for the whole shipment in KG.
  Also called: Peso Bruto Total, Total Gross Wt,
  Gross Weight, Peso Bruto.
  If shown in LBS and KGS, extract the KGS value.

total_weight_kgs:
  Same as total_gross_weight — total shipment 
  weight in KG. Use this if a KGS value is found 
  near the invoice totals.

total_qty:
  Total piece count for the entire invoice.
  Also called: Total Piezas, Total PZA, 
  Total Shipping PCS, Total Bultos, Total QTY.

total_pieces:
  Total number of packages or bundles.
  Also called: Total Bultos, Total Bundles,
  Total Packages, No. of Packages.

LINE ITEM FIELDS — extract one object per line item:

line_number:
  Row/line number if shown (LN, #, No., Línea).
  Return null if not present.

part_number:
  The item/part identifier.
  Also called: Part No, Part #, PART/MODEL #,
  No. Parte, Número de Parte, Item No, SKU,
  Article, Code.
  For Avery-style invoices: the number before 
  the dash in each item block.

description:
  The item description in ENGLISH.
  If bilingual: prefer the English version.
  If English is in parentheses, extract that.
  If English is on a second line, extract that.
  If Spanish only: translate or use as-is.

hts_code:
  Harmonized tariff code.
  Also called: HTS, Fraccion, Fracción, 
  FRACCION, HS Code, Tariff Code, HTS Code.
  Format as XXXX.XX.XXXX (e.g. 3926.10.0000).
  If shown as "MX XXXXXXXXXX / US XXXXXXXXXX",
  extract ONLY the US code (after "US ").
  If shown as "FRACCION: 8536.20.9900", 
  extract "8536.20.9900".
  Strip any duty rate percentages (0%, 5% etc).
  Strip country prefixes (MX, US, CN).

country_of_origin:
  Country where the goods were manufactured.
  Also called: Origin, Origen, País Origen,
  Country of Origin, COO, Made In.
  Return as 2-letter ISO code:
    Mexico/MX/México → MX
    China/CN/PRC → CN
    United States/US/USA → US
    Vietnam/VN/Viet Nam → VN
    Germany/DE/Alemania → DE
    Italy/IT/Italia → IT

qty:
  Quantity of this line item.
  Also called: QTY, Cantidad, Qty, PZA, PCS, EA.
  If merged with unit (e.g. "408EA", "783PZA"), 
  extract only the number.
  Return as a number, no commas.

unit:
  Unit of measure.
  Also called: UOM, Unit, Unidad, UM.
  If merged with qty (e.g. "408EA"), 
  extract only the letters.
  Common values: EA, PZA, PCS, KG, LB, M2.

unit_price:
  Price per unit.
  Also called: Unit Price, Precio Unitario,
  Unit Value, Valor Unitario, Price Each.
  Return as a number.

extended_price:
  Total value for this line (qty × unit_price).
  Also called: Extended Price, Total Price,
  Precio Total, Total Comercial, Total Comm V,
  Extended Amount, Line Total, Amount.
  Return as a number.

net_weight:
  Net weight of this line item in KG.
  Also called: Peso Neto, Net Wt, Net Weight,
  Peso Neto Kg.
  Return as a number. Return null if not 
  available per line item.

gross_weight:
  Gross weight of this line item in KG.
  Also called: Peso Bruto, Gross Wt, 
  Gross Weight, Peso Bruto Kg.
  Return as a number. Return null if not 
  available per line item.

RULES:
1. Extract EVERY line item. Never stop early.
2. Never skip a row. Never merge rows.
3. Do not include totals, subtotals, or 
   summary rows as line items.
4. Return null for any field not found.
5. Do not invent or estimate values.
6. Preserve original row order.
7. Numbers must be plain numbers — no commas, 
   no currency symbols, no units.
8. Return ONLY valid JSON. No explanation.
   No markdown fences.

RETURN THIS EXACT STRUCTURE:
{
  "invoice_number": null,
  "invoice_date": null,
  "ship_to_name": null,
  "ship_to_address": null,
  "ship_to_city": null,
  "ship_to_state": null,
  "scac": null,
  "entry": null,
  "seal": null,
  "pedimento": null,
  "purchase_order_number": null,
  "total_invoice_value": null,
  "currency": null,
  "total_gross_weight": null,
  "total_weight_kgs": null,
  "total_qty": null,
  "total_pieces": null,
  "line_items": [
    {
      "line_number": null,
      "part_number": null,
      "description": null,
      "hts_code": null,
      "country_of_origin": null,
      "qty": null,
      "unit": null,
      "unit_price": null,
      "extended_price": null,
      "net_weight": null,
      "gross_weight": null
    }
  ]
}

INVOICE TEXT:
"""


# ---------- prompt assembler ----------


def build_extraction_prompt(supplier_profile: dict | None = None) -> tuple[str, str]:
    """
    Return a ``(system_prompt, user_prompt)`` tuple for the OpenAI chat API.

    The base ``user_prompt`` ends with ``"INVOICE TEXT:\\n"`` so the caller
    can append the raw document text directly::

        system_prompt, user_prompt = build_extraction_prompt(profile)
        full_user_message = user_prompt + document_text[:8000]

    When *supplier_profile* contains a ``format_notes`` / ``quirks`` value,
    a supplier-specific notes block is appended before ``"INVOICE TEXT:\\n"``
    so the generic base prompt handles 95 % of cases and the quirks handle
    the remaining supplier-specific edge cases.
    """
    user_prompt = _USER_PROMPT

    if supplier_profile and supplier_profile.get("format_notes"):
        supplier_name = supplier_profile.get("supplier_name", "this supplier")
        quirks_block = (
            f"\n\nSUPPLIER-SPECIFIC NOTES FOR {supplier_name}:\n"
            f"{supplier_profile['format_notes']}\n\n"
        )
        # Insert the quirks block just before the final "INVOICE TEXT:\n" line
        user_prompt = _USER_PROMPT.replace("\nINVOICE TEXT:\n", quirks_block + "INVOICE TEXT:\n")

    return _SYSTEM_PROMPT, user_prompt
