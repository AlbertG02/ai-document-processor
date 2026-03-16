
---

## `docs/roadmap.md`

```md
# Spear Docs MVP Roadmap

## Overview

This roadmap defines the incremental build plan for the Spear Docs MVP.

The project should be built in small, testable steps. Each phase should be completed and validated before moving to the next one.

The goal is to avoid:
- overengineering
- duplicated logic
- architecture drift
- large untested feature drops

---

## Core Product Goal

Build an MVP that allows a single authenticated user to:
1. upload a freight-related document
2. extract structured data from it
3. review and edit extracted fields
4. export final data to CSV or Excel

---

## Development Principles

### 1. Build one layer at a time
Do not build multiple major features in one step.

### 2. Keep each phase testable
Every phase should result in something that can be run and validated.

### 3. Keep scope narrow
Do not add features that are not necessary for the MVP.

### 4. Prefer working software over premature abstractions
Keep implementations simple until real complexity appears.

---

## Phase 1 — Project Scaffold

### Goal
Set up the monorepo and starter applications.

### Deliverables
- `apps/web` Next.js app exists
- `apps/api` FastAPI app exists
- `supabase/migrations` exists
- `docs/` exists with source-of-truth docs
- FastAPI health endpoint works
- frontend app shell runs locally

### Definition of Done
- frontend starts successfully
- backend starts successfully
- `GET /api/v1/health` returns success

---

## Phase 2 — Database Schema and Supabase Setup

### Goal
Create the MVP database schema and establish the foundation for auth, storage, and ownership.

### Deliverables
- initial SQL migration
- storage bucket convention defined
- row-level security policies drafted or implemented
- local environment variables documented

### Definition of Done
- tables exist in Supabase
- schema matches `/docs/db-schema.md`
- storage bucket is ready for document uploads

---

## Phase 3 — Authentication

### Goal
Allow users to sign up, log in, and access protected screens.

### Deliverables
- Supabase auth integration in frontend
- login page
- signup page
- authenticated session handling
- protected dashboard route
- backend auth verification for protected APIs

### Definition of Done
- user can sign up
- user can log in
- logged-in user can access protected UI
- backend can identify authenticated user for protected routes

---

## Phase 4 — Document Upload

### Goal
Allow authenticated users to upload a document and create a document record.

### Deliverables
- upload page or upload component
- backend upload endpoint
- storage integration with Supabase
- document metadata saved in database
- document list view in dashboard

### Definition of Done
- user uploads a PDF or image
- file is stored successfully
- document row is created
- document appears in dashboard list with `uploaded` status

---

## Phase 5 — Extraction Pipeline

### Goal
Extract structured data from an uploaded document.

### Deliverables
- extraction service
- OpenAI integration
- document status update flow
- extracted JSON saved to database
- optional population of `document_items`

### Definition of Done
- user can trigger extraction for a document
- document status changes to `processing`
- successful extraction saves `extracted_json`
- document status changes to `needs_review`
- failed extraction sets status to `failed`

---

## Phase 6 — Review and Edit UI

### Goal
Allow the user to review and edit extracted data.

### Deliverables
- document detail page
- extraction result display
- editable review table
- save reviewed data endpoint
- reviewed JSON stored in database

### Definition of Done
- user can open a processed document
- extracted fields are visible
- fields can be edited
- reviewed data can be saved
- document status changes to `completed`

---

## Phase 7 — Export

### Goal
Allow the user to export final data.

### Deliverables
- CSV export endpoint
- Excel export endpoint
- export button in frontend
- file download flow

### Definition of Done
- user can export reviewed data as CSV
- user can export reviewed data as Excel
- export uses finalized data when available

---

## Phase 8 — MVP Polish

### Goal
Make the product demo-ready.

### Deliverables
- loading states
- error states
- empty states
- cleaner dashboard UX
- basic validation and messaging
- demo seed/sample files
- better prompt tuning for extraction reliability

### Definition of Done
- core flows feel stable
- app is presentable for demos
- obvious UX rough edges are reduced

---

## Suggested Build Order for Cursor

Each major phase should be broken into smaller prompts.

### Recommended order
1. scaffold repo
2. scaffold backend
3. scaffold frontend
4. create migrations
5. implement auth
6. implement upload
7. implement extraction
8. implement review UI
9. implement export
10. polish

---

## Suggested Milestones

## Milestone 1
Frontend and backend both run locally.

## Milestone 2
Authenticated user can log in and see dashboard.

## Milestone 3
Authenticated user can upload a document.

## Milestone 4
Uploaded document can be extracted.

## Milestone 5
Extracted fields can be reviewed and edited.

## Milestone 6
Reviewed data can be exported.

---

## What Not To Build Yet

These items are explicitly out of scope for the first MVP:
- organizations or team accounts
- subscription billing
- admin dashboards
- background queue systems
- webhooks
- third-party system integrations
- OCR vendor abstraction
- batch upload pipelines
- custom document template builder
- analytics dashboards

Do not add these unless explicitly instructed.

---

## Cursor Workflow Rules

For each feature:
1. ask Cursor for a brief implementation plan first
2. review the plan
3. implement only that small step
4. test it before moving on
5. commit before starting the next feature

### Cursor Prompt Rules
Each prompt should:
- focus on one feature
- define allowed files/folders
- define what not to touch
- reference `/docs` as source of truth

---

## Suggested Commit Sequence

- `chore: scaffold monorepo structure`
- `feat: add fastapi app shell and health endpoint`
- `feat: add nextjs app shell`
- `feat: add initial supabase schema`
- `feat: add auth flow`
- `feat: add document upload flow`
- `feat: add extraction pipeline`
- `feat: add review workflow`
- `feat: add export functionality`

---

## Immediate Next Step

The immediate next step after creating these docs is:

### Build Phase 1
- scaffold the monorepo
- create minimal backend app
- create minimal frontend app
- confirm local startup works

Do not move to auth until that is working.