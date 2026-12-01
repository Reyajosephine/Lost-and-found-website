# CampusFind Security Architecture

## Privacy & Access Control

1. **Public vs. Private Data Separation**:
   - `items` contains zero PII (no phone numbers, emails, or storage locations).
   - `item_private_details` stores `phone_number`, `exact_location`, `private_identifying_details`, `current_storage_location`, and `internal_admin_notes`.
   - Public endpoints return `PublicItemOut` only; `AdminItemOut` is strictly gated by `require_admin` and audited via `SENSITIVE_RECORD_ACCESS`.
2. **Authentication & Role Enforcement**:
   - Approved college email domains enforced at registration (`ALLOWED_EMAIL_DOMAINS`).
   - Mandatory email verification (`REQUIRE_EMAIL_VERIFICATION=true`).
   - Registration endpoint restricts `user_type` to `student` or `staff`; students cannot register as `admin`.
   - Separate `/admin/login` and `/api/auth/admin-login` endpoint logging every admin sign-in.
   - Super-admin (`super_admin`) role required to promote/demote administrator roles (`PATCH /api/admin/users/{id}/role`).
3. **Session, CSRF & XSS Protection**:
   - Browser sessions use `HttpOnly`, `SameSite=Lax` cookies (`cf_access_token`) paired with double-submit CSRF validation (`X-CSRF-Token` header matching `cf_csrf_token`).
   - Jinja2 autoescaping and `CF.escapeHtml()` in Vanilla JS prevent stored/reflected XSS.
   - `SecurityHeadersMiddleware` sets CSP, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy`.
4. **Consent-Based Chat Security**:
   - Every REST and WebSocket chat request verifies conversation membership (`reporter_id` or `claimant_id`).
   - Messages are blocked until `reporter_consent == 'accepted'` and `status == 'active'`.
   - Email addresses and phone numbers are blocked from chat messages to protect personal contact details.
5. **Upload & Storage Security**:
   - Magic-byte inspection (JPEG/PNG/WEBP for images; +PDF for ownership proof), file size limits (`MAX_UPLOAD_SIZE_MB`), UUID filenames, and EXIF metadata stripping via Pillow.
   - `private-evidence` bucket is never public; downloads go through RBAC-checked FastAPI endpoints and log `VIEW_PRIVATE_EVIDENCE` on admin access.
6. **Rate Limiting & Append-Only Audit Logs**:
   - Sliding-window rate limiting across auth, uploads, messaging, and general API traffic (`429 Too Many Requests`).
   - PostgreSQL trigger prevents `UPDATE` or `DELETE` on `audit_logs`.
