
---

## `docs/db-schema.md`

```md
# Spear Docs Database Schema

## Overview

Spear Docs uses Supabase PostgreSQL.

The MVP database design should be:
- simple
- flexible
- easy to query
- safe for single-user ownership
- compatible with freight document variability

The schema should avoid over-normalization early. Extraction results will be stored primarily in JSON so the product can evolve before locking into rigid field structures.

---

## Core Tables

The MVP uses these application tables:

- `profiles`
- `documents`
- `document_extractions`
- `document_items`

Supabase Auth also provides:
- `auth.users`

---

## 1. profiles

### Purpose
Stores a public-facing app profile linked to the authenticated Supabase user.

### Source of Truth
`auth.users` is the auth source of truth. `profiles` is the app-facing user table.

### Columns

| column      | type        | notes |
|-------------|-------------|------|
| id          | uuid        | primary key, references `auth.users(id)` |
| email       | text        | user email |
| created_at  | timestamptz | defaults to current timestamp |

### Notes
- each profile row corresponds to one auth user
- all user-owned records should reference `profiles.id`

---

## 2. documents

### Purpose
Stores metadata for uploaded files and tracks document processing lifecycle.

### Columns

| column         | type        | notes |
|----------------|-------------|------|
| id             | uuid        | primary key |
| user_id        | uuid        | references `profiles(id)` |
| file_name      | text        | original uploaded filename |
| file_path      | text        | storage path in Supabase Storage |
| mime_type      | text        | uploaded file MIME type |
| file_size      | bigint      | file size in bytes |
| document_type  | text        | detected or selected type |
| status         | text        | document lifecycle status |
| error_message  | text        | nullable, populated on failure |
| created_at     | timestamptz | defaults to current timestamp |
| updated_at     | timestamptz | defaults to current timestamp |

### Allowed `status` values
- `uploaded`
- `processing`
- `needs_review`
- `completed`
- `failed`

### Allowed `document_type` values for MVP
These may be stored as plain text for flexibility:
- `commercial_invoice`
- `bill_of_lading`
- `packing_list`
- `shipment_manifest`
- `unknown`

### Notes
- each document belongs to one user
- each uploaded file should create one document record
- status drives dashboard and review UI behavior

---

## 3. document_extractions

### Purpose
Stores structured extraction results for a document.

### Columns

| column          | type        | notes |
|-----------------|-------------|------|
| id              | uuid        | primary key |
| document_id     | uuid        | references `documents(id)` |
| extracted_json  | jsonb       | raw AI extraction output |
| reviewed_json   | jsonb       | user-corrected/final version |
| confidence      | numeric     | nullable, optional |
| model_name      | text        | nullable, model used for extraction |
| created_at      | timestamptz | defaults to current timestamp |
| updated_at      | timestamptz | defaults to current timestamp |

### Notes
- a document should generally have one active extraction row in MVP
- `extracted_json` stores the model output
- `reviewed_json` stores user-confirmed output
- exports should prefer `reviewed_json` when available

---

## 4. document_items

### Purpose
Stores line-item style rows extracted from freight documents when needed for easier table rendering and export.

### Why this table exists
Many logistics documents contain repeated line items such as:
- part numbers
- descriptions
- quantities
- unit values
- weights

Although extraction JSON remains the flexible source of truth, `document_items` can simplify review-table rendering and export logic.

### Columns

| column        | type        | notes |
|---------------|-------------|------|
| id            | uuid        | primary key |
| document_id   | uuid        | references `documents(id)` |
| row_index     | integer     | original order of row |
| part_number   | text        | nullable |
| description   | text        | nullable |
| quantity      | numeric     | nullable |
| unit          | text        | nullable |
| unit_value    | numeric     | nullable |
| line_value    | numeric     | nullable |
| weight        | numeric     | nullable |
| country_of_origin | text    | nullable |
| hts_code      | text        | nullable |
| created_at    | timestamptz | defaults to current timestamp |
| updated_at    | timestamptz | defaults to current timestamp |

### Notes
- use this table only if it materially improves review/export UX
- it is acceptable for some document types to have zero item rows
- row order should be preserved with `row_index`

---

## Relationships

```txt
auth.users
    │
    └── profiles
          │
          └── documents
                ├── document_extractions
                └── document_items


Ownership Rules
Rule 1

Every document must belong to exactly one authenticated user.

Rule 2

Users may only access their own rows.

Rule 3

All child data must inherit ownership through the parent document.