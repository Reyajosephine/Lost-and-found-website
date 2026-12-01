import logging
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Category, Profile, SystemSetting
from app.services.supabase_client import supabase_auth_service

logger = logging.getLogger("campusfind")

DEFAULT_CATEGORIES = [
    ("Electronics & Gadgets", "electronics", "laptop", "Laptops, phones, earbuds, calculators, chargers, USB drives"),
    ("ID Cards & Keys", "id-cards-keys", "key-round", "Student/staff ID cards, dorm keys, bike locks, access fobs"),
    ("Bags & Backpacks", "bags-backpacks", "backpack", "Backpacks, laptop sleeves, totes, gym bags, pouches"),
    ("Books & Stationery", "books-stationery", "book-open", "Textbooks, notebooks, lab manuals, pens, folders"),
    ("Wallets & Accessories", "wallets-accessories", "wallet", "Wallets, watches, glasses, jewelry, water bottles"),
    ("Clothing & Gear", "clothing-gear", "shirt", "Jackets, hoodies, umbrellas, sports equipment, helmets"),
    ("Documents & Lab Gear", "documents-lab", "file-text", "Certificates, lab coats, safety goggles, project kits"),
    ("Other Items", "other", "package", "Any other misplaced or found campus belongings"),
]


def ensure_seed_data(db: Session) -> None:
    settings = get_settings()
    if settings.is_postgres:
        db.execute(
            text(
                "ALTER TABLE public.item_returns "
                "ADD COLUMN IF NOT EXISTS proof_image_path TEXT NOT NULL DEFAULT ''"
            )
        )
        db.commit()
    for name, slug, icon, desc in DEFAULT_CATEGORIES:
        if not db.query(Category).filter(Category.slug == slug).first():
            db.add(Category(name=name, slug=slug, icon=icon, description=desc))

    defaults = {
        "claim_response_timeout_hours": (
            str(settings.CLAIM_RESPONSE_TIMEOUT_HOURS),
            "Hours before an unanswered ownership request escalates to admin",
        ),
        "allowed_email_domains": (
            settings.ALLOWED_EMAIL_DOMAINS,
            "Comma-separated approved college email domains",
        ),
        "require_admin_approval_for_items": (
            "true" if settings.REQUIRE_ADMIN_APPROVAL_FOR_ITEMS else "false",
            "Require admin verification before new reports appear publicly",
        ),
    }
    for key, (val, desc) in defaults.items():
        row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
        if not row:
            db.add(SystemSetting(key=key, value=val, description=desc))
        elif key == "allowed_email_domains" and row.value == "college.edu,campus.edu" and val != "college.edu,campus.edu":
            row.value = val

    db.commit()

    _ensure_default_admin(db, settings)


def _ensure_default_admin(db: Session, settings) -> None:
    email = settings.DEFAULT_ADMIN_EMAIL.strip().lower()
    password = settings.DEFAULT_ADMIN_PASSWORD
    if not email or not password or not settings.is_supabase_configured:
        return

    try:
        user_id = supabase_auth_service.ensure_admin_user(
            email=email,
            password=password,
            full_name=settings.DEFAULT_ADMIN_NAME,
        )
        if not user_id:
            return
        uid = uuid.UUID(user_id)

        profile = db.query(Profile).filter(Profile.id == uid).first()
        if profile:
            if profile.role != "super_admin" or profile.account_status != "active":
                profile.role = "super_admin"
                profile.account_status = "active"
                db.commit()
            return

        by_email = db.query(Profile).filter(Profile.email == email).first()
        if by_email:
            # Preserve legacy profile row if referenced by audit_logs/FKs, and create profile for active auth uid
            by_email.email = f"legacy_{by_email.id}_{email}"
            db.flush()
            db.add(
                Profile(
                    id=uid,
                    full_name=settings.DEFAULT_ADMIN_NAME,
                    email=email,
                    department="Administration",
                    year_of_study="",
                    user_type="staff",
                    role="super_admin",
                    account_status="active",
                )
            )
            db.commit()
            logger.info("Created default super_admin profile for auth uid=%s (%s)", uid, email)
            return

        db.add(
            Profile(
                id=uid,
                full_name=settings.DEFAULT_ADMIN_NAME,
                email=email,
                department="Administration",
                year_of_study="",
                user_type="staff",
                role="super_admin",
                account_status="active",
            )
        )
        db.commit()
        logger.info("Seeded default super_admin account: %s", email)
    except Exception as exc:
        db.rollback()
        logger.warning("Default admin seed skipped: %s", exc)


def get_setting_value(db: Session, key: str, fallback: str) -> str:
    row = db.query(SystemSetting).filter(SystemSetting.key == key).first()
    return row.value if row else fallback
