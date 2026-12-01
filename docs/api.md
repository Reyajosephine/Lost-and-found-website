# CampusFind REST & WebSocket API Reference

## Authentication (`/api/auth`)
- `POST /api/auth/register` – Register verified student/staff account (approved college domains only).
- `POST /api/auth/login` – User portal sign-in (sets HttpOnly session & CSRF cookies).
- `POST /api/auth/admin-login` – Admin portal sign-in (requires `admin`/`super_admin`, writes `ADMIN_LOGIN` audit log).
- `GET /api/auth/me` – Current authenticated profile.
- `PATCH /api/auth/profile` – Update permitted profile fields (`full_name`, `department`, `year_of_study`).
- `GET /api/auth/activity-summary` – Account report/claim counts.
- `POST /api/auth/forgot-password` – Trigger Supabase password reset email.
- `POST /api/auth/reset-password` – Update password using recovery token.
- `POST /api/auth/change-password` – Change password for signed-in user.
- `POST /api/auth/logout` – Clear session cookies.

## Items & User Dashboard (`/api`)
- `GET /api/health` – Health & configuration status.
- `GET /api/categories` – List item categories.
- `GET /api/user/dashboard` – Authenticated user stats, recent items, and own reports.
- `GET /api/items` – Paginated public-safe item browsing with search, type, category, location, department, date, and status filters.
- `GET /api/items/{item_id}` – Public item details (includes owner private details only for the item owner).
- `POST /api/items/lost` – Multipart form report for a lost item (optional photo).
- `POST /api/items/found` – Multipart form report for a found item (photo required).
- `PATCH /api/items/{item_id}` – Owner edit for pending/active reports.
- `DELETE /api/items/{item_id}` – Owner delete for pending/active reports.

## Claims & Consent (`/api/claims`)
- `POST /api/claims` – Submit ownership recovery request with optional private proof file.
- `GET /api/claims/my` – List claims submitted by or received by the authenticated user.
- `GET /api/claims/{claim_id}` – Claim detail for claimant, reporter, or admin.
- `GET /api/claims/{claim_id}/evidence/{evidence_id}/download` – Private evidence download (uploading claimant or admin only).
- `POST /api/claims/{claim_id}/decision` – Reporter accepts (`accept`) or declines (`decline`) consent request.
- `POST /api/claims/{claim_id}/escalate` – Escalate claim to `admin_assistance_required`.
- `POST /api/claims/{claim_id}/cancel` – Claimant cancels eligible pending claim.

## Conversations & Real-Time Chat
- `GET /api/conversations` – List user's recovery conversations.
- `GET /api/conversations/{conversation_id}/messages` – Read messages (marks incoming messages read).
- `POST /api/conversations/{conversation_id}/messages` – Send message (consent + PII check enforced).
- `POST /api/conversations/{conversation_id}/attachments` – Upload validated image attachment to private storage.
- `GET /api/conversations/{conversation_id}/attachments/{filename}` – Authorized attachment download.
- `POST /api/conversations/{conversation_id}/close` – Close conversation.
- `POST /api/conversations/{conversation_id}/report` – Report abusive message to admins.
- `WS /ws/conversations/{conversation_id}` – Real-time WebSocket message stream.

## Notifications (`/api/notifications`)
- `GET /api/notifications` – List user notifications.
- `PATCH /api/notifications/{notification_id}/read` – Mark single notification read.
- `POST /api/notifications/read-all` – Mark all notifications read.

## Admin Portal (`/api/admin`)
- `GET /api/admin/dashboard` – Live KPIs, recent reports, pending claims, Chart.js series, frequent locations.
- `GET /api/admin/reports` – List all reports with private metadata.
- `GET /api/admin/reports/{item_id}` – Inspect full report + private details (audit-logged).
- `PATCH /api/admin/reports/{item_id}` – Approve, reject, archive, mark duplicate, or edit report.
- `DELETE /api/admin/reports/{item_id}` – Permanently remove report.
- `GET /api/admin/claims` – Filterable recovery claims queue.
- `POST /api/admin/claims/{claim_id}/approve` – Approve ownership claim.
- `POST /api/admin/claims/{claim_id}/reject` – Reject claim with reason.
- `POST /api/admin/claims/{claim_id}/request-evidence` – Request additional ownership verification.
- `POST /api/admin/claims/{claim_id}/assign` – Assign claim to an admin.
- `GET /api/admin/communications` – Declined, escalated, closed, and reported threads + abuse reports.
- `GET /api/admin/communications/{conversation_id}/messages` – Audit-logged inspection of escalated/reported chat history.
- `POST /api/admin/communications/{conversation_id}/messages` – Post official admin message.
- `GET /api/admin/users` – Search/filter registered users.
- `PATCH /api/admin/users/{user_id}/status` – Activate or suspend user account.
- `PATCH /api/admin/users/{user_id}/role` – Super-admin role management.
- `GET /api/admin/returns` – List scheduled/completed item returns.
- `POST /api/admin/returns` – Schedule return and issue one-time collection verification code.
- `POST /api/admin/returns/{return_id}/verify` – Verify one-time code and complete handover.
- `GET /api/admin/audit-logs` – View append-only audit logs.
- `GET /api/admin/settings` / `PATCH /api/admin/settings` – Configure timeout hours, domains, and moderation policy.
