
---

## `docs/api-spec.md`

```md
# Spear Docs API Specification

## Overview

This document defines the MVP backend API for Spear Docs.

The backend is built with FastAPI and serves the Next.js frontend.

### API Goals
- support authentication-aware document workflows
- support upload and extraction
- support review and correction of extracted data
- support CSV and Excel export
- keep the API small and predictable for MVP

---

## API Versioning

All routes should be namespaced under:

```txt
/api/v1