# Spear Docs Architecture

## Overview

Spear Docs is a SaaS document parser for logistics and freight companies, especially those operating in Laredo and South Texas.

The goal of the MVP is to help companies reduce manual data entry by extracting structured data from freight-related documents such as:

- commercial invoices
- bills of lading
- packing lists
- shipment manifests

Users should be able to:

1. create an account and log in
2. upload documents
3. extract structured data from documents
4. review and edit extracted fields
5. export final data to CSV or Excel

---

## MVP Tech Stack

### Frontend
- Next.js
- Tailwind CSS

### Backend
- FastAPI (Python)

### AI Extraction
- OpenAI API

### Database / Auth / Storage
- Supabase

### Hosting
- Vercel for frontend
- backend hosted separately
- Supabase for database, auth, and file storage

---

## System Responsibilities

### Frontend Responsibilities
The frontend is responsible for:
- rendering the UI
- handling auth state
- allowing users to upload documents
- displaying document status
- showing extracted fields in a review table
- allowing users to edit extracted fields
- triggering export actions

The frontend should remain thin and should not contain document-processing business logic.

### Backend Responsibilities
The backend is responsible for:
- receiving authenticated API requests
- orchestrating document upload flows
- interacting with Supabase storage and database
- preparing document content for extraction
- calling the OpenAI API
- validating and normalizing extraction output
- saving extracted and reviewed data
- generating CSV and Excel exports

### Supabase Responsibilities
Supabase is responsible for:
- user authentication
- PostgreSQL database
- file storage
- row-level security

### OpenAI Responsibilities
The OpenAI API is responsible for:
- document type classification if needed
- extraction of structured fields from document text/images
- returning structured JSON in a defined format

---

## High-Level Flow

### Authentication Flow
1. Approved users can log in with pre-created accounts
2. Frontend stores session
3. Frontend sends authenticated requests to the backend
4. Backend verifies user identity before protected actions

### Upload and Extraction Flow
1. User uploads a PDF or image from the frontend
2. Backend creates a document record
3. File is stored in Supabase Storage
4. Document status changes to `processing`
5. Backend extracts content and sends it to OpenAI
6. Structured result is saved in the database
7. Document status changes to `needs_review`
8. Frontend displays the extracted data in a review UI

### Review and Export Flow
1. User reviews and edits extracted fields
2. Frontend sends reviewed data to backend
3. Backend saves reviewed data
4. Document status changes to `completed`
5. User exports final data as CSV or Excel

---

## MVP Scope Rules

### In Scope
- email/password authentication
- single-user document ownership
- upload of one document at a time
- support for PDF and image upload
- extraction of structured data
- editable review table
- CSV and Excel export

### Out of Scope for MVP
- team workspaces
- billing and subscriptions
- usage quotas
- background job infrastructure
- audit/version history
- advanced OCR pipeline orchestration
- multi-document batch workflows
- custom user-defined extraction templates
- external integrations with TMS/ERP systems

---

## Architecture Principles

### 1. Build incrementally
The system should be built in small, testable steps.

### 2. Keep the frontend thin
Business logic belongs in the backend.

### 3. Keep extraction output flexible
Use JSON storage first before over-normalizing freight-specific fields.

### 4. Avoid overengineering
Do not add extra services, abstractions, or infrastructure until needed.

### 5. Keep feature boundaries clear
Each feature should be implemented in its own area of the codebase.

---

## Repository Structure

```txt
spear-docs/
├── apps/
│   ├── web/              # Next.js frontend
│   └── api/              # FastAPI backend
├── supabase/
│   └── migrations/       # SQL migrations
├── docs/
│   ├── architecture.md
│   ├── db-schema.md
│   ├── api-spec.md
│   └── roadmap.md
└── README.md