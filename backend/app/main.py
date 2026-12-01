import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import IS_VERCEL, STATIC_DIR, get_settings
from app.database import Base, SessionLocal, engine
from app.middleware.rate_limit import SecurityHeadersMiddleware
from app.models import Base as ModelsBase  # noqa: F401
from app.routes import admin, auth, claims, conversations, items, notifications, pages
from app.services.escalation_service import escalate_timed_out_claims
from app.services.seed_service import ensure_seed_data

logger = logging.getLogger("campusfind")
settings = get_settings()


async def _escalation_loop():
    while True:
        try:
            await asyncio.sleep(settings.ESCALATION_SWEEP_INTERVAL_SECONDS)
            db = SessionLocal()
            try:
                count = escalate_timed_out_claims(db)
                if count:
                    logger.info("Auto-escalated %d timed-out claim(s).", count)
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Escalation sweep error: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Initialize schema in local SQLite dev/test environments; in Supabase Postgres use Alembic / schema.sql
    if not settings.is_postgres:
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_seed_data(db)
    except Exception as exc:
        logger.warning("Startup seed check skipped/deferred: %s", exc)
    finally:
        db.close()

    task = None if IS_VERCEL else asyncio.create_task(_escalation_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        description="CampusFind – Secure College Lost & Found Management System",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(
        SecurityHeadersMiddleware,
        api_limit_per_minute=settings.RATE_LIMIT_API_PER_MINUTE,
    )

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    else:
        logger.warning("Static directory not found at %s; /static mount skipped.", STATIC_DIR)

    @app.get("/api/health", tags=["Health"])
    def health_check():
        return {
            "status": "ok",
            "app": settings.APP_NAME,
            "supabase_configured": settings.is_supabase_configured,
        }

    app.include_router(auth.router)
    app.include_router(items.router)
    app.include_router(claims.router)
    app.include_router(conversations.router)
    app.include_router(notifications.router)
    app.include_router(admin.router)
    app.include_router(pages.router)

    return app


app = create_app()
