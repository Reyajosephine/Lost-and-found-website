# CampusFind Database Design

## Schema Files

- [`database/schema.sql`](../database/schema.sql): Complete PostgreSQL DDL, constraints, partial unique indexes, and triggers.
- [`database/policies.sql`](../database/policies.sql): Row Level Security (RLS) policies for all tables and Supabase Storage buckets.
- [`database/seed.sql`](../database/seed.sql): Default item categories and system configuration defaults.
- [`database/migrations/`](../database/migrations/): Alembic migration environment and initial schema revision.

## Tables

| Table | Purpose | Sensitivity |
|---|---|---|
| `profiles` | Verified college users, department, role, account status | Restricted to owner & admins |
| `categories` | Item categories for filtering | Readable by verified users |
| `items` | Public-safe lost & found metadata only | Approved items visible to verified users |
| `item_private_details` | Reporter phone, exact spot, hidden identifying details, storage location, internal admin notes | Owner & admins only |
| `item_images` | Public-safe item image references (`item-images` bucket) | Follows item visibility |
| `claims` | Ownership recovery claims & escalation metadata | Claimant, reporter, and admins |
| `claim_evidence` | Private ownership proof files (`private-evidence` bucket) | Uploading claimant & admins only |
| `conversations` | Consent-gated recovery chat threads | Participants & admins |
| `messages` | Chat text, system events, and private image attachments | Participants & authorized admin moderation |
| `notifications` | Privacy-safe user & admin alerts | Owner only |
| `item_returns` | Handover records with bcrypt-hashed one-time collection code | Involved users & admins |
| `audit_logs` | Append-only administrative audit trail (UPDATE/DELETE blocked by trigger) | Admins only |
| `admin_assignments` | Claim review assignments among administrators | Admins only |
| `user_reports` | Moderation reports for inappropriate chat messages | Reporter & admins |
| `system_settings` | Configurable timeout hours, allowed domains, and moderation toggle | Admins only |
