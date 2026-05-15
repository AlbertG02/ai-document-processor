# Spear Docs

Automated document processingworkflows: upload invoices and related PDFs, **extract structured fields** with an LLM, **learn per-supplier formats**, and **review batches** before export.

## What it does

- **Auth** — Supabase-backed sign-in for the web app; the API verifies JWTs for protected routes.
- **Ingestion** — Upload documents to object storage, track metadata in Postgres.
- **Extraction** — PDF text extraction (e.g. `pdfplumber`) plus **OpenAI**-driven structured extraction using prompts tuned for freight/invoicing fields.
- **Suppliers** — Supplier profiles so the system can **detect format** and improve consistency across repeat senders.
- **Batches** — Session-based batch upload and review tables for human-in-the-loop QA.

## Stack

| Layer | Technology |
| --- | --- |
| API | Python 3, **FastAPI**, Uvicorn |
| Web | **Next.js** (App Router), React, TypeScript, Tailwind CSS |
| Data & auth | **Supabase** (Postgres, Auth, Storage) |
| AI | **OpenAI** API (`gpt-4o` for extraction in current code) |
| Documents | `pdfplumber`, `openpyxl` |

SQL migrations live in `supabase/migrations/`.

## Repository layout

```
apps/api/     # FastAPI service (Spear Docs API)
apps/web/     # Next.js dashboard & batch UI
supabase/     # Database migrations
```

## Prerequisites

- Node.js 20+ and npm (for the web app)
- Python 3.11+ and a virtualenv (for the API)
- A **Supabase** project (Auth, Postgres, Storage) with a **`documents`** storage bucket (or align bucket name with the API)
- An **OpenAI** API key

## Configuration

Create environment files locally (they are gitignored — do not commit secrets).

**`apps/api/.env`** (backend — Pydantic reads these; names are case-insensitive but this is the conventional form):

| Variable | Purpose |
| --- | --- |
| `SUPABASE_URL` | Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | Service role key (**server only**; bypasses RLS — never expose to the browser) |
| `OPENAI_API_KEY` | OpenAI API key for extraction |

**`apps/web/.env.local`** (frontend — Next.js public vars are embedded in the client bundle):

| Variable | Purpose |
| --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | Same Supabase URL as above |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase **anon** public key (RLS should protect your data) |

Apply migrations to your Supabase database (Supabase CLI or SQL editor) using the files under `supabase/migrations/`.

## Run locally

**API** (from repo root):

```bash
cd apps/api
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- API root: http://localhost:8000  
- Health check: http://localhost:8000/api/v1/health  

**Web app:**

```bash
cd apps/web
npm install
npm run dev
```

- App: http://localhost:3000  

CORS is configured for `http://localhost:3000` → `localhost:8000`.

## API surface (v1)

Routers are mounted under `/api/v1`: health, documents, extractions, suppliers, batches. Open the interactive docs at **http://localhost:8000/docs** when the API is running.

## License

No license is specified in this repository; add a `LICENSE` file if you want to clarify terms for reuse.
