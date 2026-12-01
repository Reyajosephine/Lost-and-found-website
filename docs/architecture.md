# CampusFind Architecture

## Overview

CampusFind is a college-exclusive Lost & Found Management System built with a strict separation between **User Portal** and **Admin Portal**, a **consent-based recovery messaging system**, and a **FastAPI + Supabase PostgreSQL/Auth/Storage** security boundary.

## Technology Stack

- **Frontend**: HTML5, Tailwind CSS, Vanilla JavaScript (ES6+), Axios, Lucide Icons, Chart.js (Admin Analytics), Jinja2 SSR templates.
- **Backend**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn, FastAPI WebSockets.
- **Database**: Supabase PostgreSQL (14 core tables + `system_settings`).
- **Authentication**: Supabase Auth (verified college email domains, JWT verification, RBAC).
- **Storage**: Supabase Storage (`item-images` public-safe bucket, `private-evidence` private bucket).

## Portal Architecture

```text
Browser (Jinja2 HTML + Tailwind + Vanilla JS + Axios)
   │
   ├── Auth & SSR Pages (/login, /register, /admin/login, /dashboard, /admin/*)
   │     └── HttpOnly Session Cookie + Double-Submit CSRF Token
   │
   ├── REST API (/api/*) & WebSockets (/ws/conversations/{id})
   │     ├── SecurityHeadersMiddleware + Sliding-Window Rate Limiter
   │     ├── Dependencies: get_current_user, require_admin, require_super_admin
   │     └── Separate Schemas: PublicItemOut vs OwnerItemOut vs AdminItemOut
   │
   └── External / Data Layer
         ├── Supabase PostgreSQL + Row Level Security (RLS)
         ├── Supabase Auth (Email Domain Policy + Email Verification)
         └── Supabase Storage (Public item-images / Private private-evidence)
```

## Consent-Based Recovery Workflow

1. **Claim Submission**: Claimant submits ownership explanation, loss details, and optional private proof (`POST /api/claims`).
2. **Awaiting Consent**: Claim starts in `awaiting_reporter` with a configurable `response_deadline_at` (default 24 hours).
3. **Reporter Decision (`POST /api/claims/{id}/decision`)**:
   - **Accept**: Conversation becomes `active` (`reporter_consent = 'accepted'`). Parties coordinate safely without exposing phone numbers or emails.
   - **Decline**: Claim transitions to `admin_assistance_required`, conversation becomes `declined`, and admins are notified.
4. **24-Hour Auto-Escalation**: Background sweep + on-demand check (`escalate_timed_out_claims`) escalates overdue `awaiting_reporter` claims to `admin_assistance_required`.
5. **Admin Verification & Return**: Admin schedules collection (`POST /api/admin/returns`), generating an 8-character one-time verification code (bcrypt-hashed). Item is marked `returned` only after code verification (`POST /api/admin/returns/{id}/verify`).
