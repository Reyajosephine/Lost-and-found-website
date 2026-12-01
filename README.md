# CampusFind – College Lost & Found Management System

**Tagline:** *Lost something? Found something? Find your way back to it.*

CampusFind is a privacy-first, college-exclusive Lost & Found Management System with separate **User** and **Admin** portals, **consent-based private recovery messaging**, **automatic 24-hour escalation**, **verified campus handover codes**, and **Supabase PostgreSQL + Auth + Storage + RLS**.

---

## Technology Stack

- **Frontend:** HTML5, Tailwind CSS, Vanilla JavaScript (ES6+), Axios, Lucide Icons, Chart.js, Jinja2 Templates
- **Backend:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn, WebSockets
- **Database & Security:** Supabase PostgreSQL (14 core tables + `system_settings`), Row Level Security (RLS), Supabase Auth, Supabase Storage (`item-images` & `private-evidence`)

---

## Local Installation Instructions

### 1. Clone & Create Virtual Environment

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### 2. Configure Environment Variables

Copy `backend\.env.example` to `backend\.env` and fill in your Supabase credentials and a strong `SECRET_KEY`:

```powershell
Copy-Item backend\.env.example backend\.env
```

Required variables in `backend/.env`:
- `SECRET_KEY` (32+ random characters)
- `ALLOWED_EMAIL_DOMAINS` (e.g., `college.edu,campus.edu`)
- `DATABASE_URL` (Supabase PostgreSQL connection string)
- `SUPABASE_URL`
- `SUPABASE_ANON_KEY`
- `SUPABASE_SERVICE_ROLE_KEY` (backend only — never exposed to frontend)
- `SUPABASE_JWT_SECRET`

### 3. Configure Supabase Database & Storage

1. In your Supabase project **SQL Editor**, execute in order:
   - [`database/schema.sql`](database/schema.sql)
   - [`database/policies.sql`](database/policies.sql)
   - [`database/seed.sql`](database/seed.sql)
   *(Alternatively, run Alembic migrations from the repository root: `backend\.venv\Scripts\alembic.exe -c backend\alembic.ini upgrade head`, then apply `database/policies.sql` and `database/seed.sql`.)*
2. In Supabase **Authentication -> Providers -> Email**, ensure **Confirm email** is enabled.
3. In Supabase **Authentication -> URL Configuration**, add `http://127.0.0.1:8000/verify-email` and `http://127.0.0.1:8000/reset-password` to Redirect URLs.
4. Confirm storage buckets `item-images` (public) and `private-evidence` (private) exist (created by `policies.sql`).
5. Create your first `super_admin` by registering normally via `/register`, verifying the email, and promoting the profile row once in Supabase SQL Editor:
   ```sql
   UPDATE public.profiles SET role = 'super_admin', account_status = 'active' WHERE email = 'admin@college.edu';
   ```

### 4. Run the Application

From `backend/`:

```powershell
cd backend
..\backend\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

Open:
- User Portal: `http://127.0.0.1:8000/login`
- Admin Portal: `http://127.0.0.1:8000/admin/login`
- API Docs: `http://127.0.0.1:8000/docs`

### 5. Run Automated Security & Functional Tests

```powershell
cd backend
.\.venv\Scripts\pytest.exe tests -v
```

---

## Production Deployment Instructions

1. Set `APP_ENV=production`, `DEBUG=false`, `COOKIE_SECURE=true`, and your production HTTPS `APP_BASE_URL` and `CORS_ORIGINS` in environment variables.
2. Run behind a TLS-terminating reverse proxy (Nginx / Caddy / Cloud Run / Render / Fly.io):
   ```bash
   uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4 --proxy-headers
   ```
3. Ensure WebSocket upgrades (`Upgrade` / `Connection` headers) are enabled on the reverse proxy for `/ws/conversations/{id}`.
4. Enable Supabase Point-in-Time Recovery / automated backups and monitor `audit_logs`.

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Database Schema & Tables](docs/database.md)
- [Security & Privacy Model](docs/security.md)
- [API Reference](docs/api.md)
