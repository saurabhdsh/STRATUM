"""Idempotently create the Humana reference account. Guarded: refuses production."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models import User
from app.services.bootstrap import seed_reference_data
from app.services.humana_pilot import seed_humana


def main() -> None:
    settings = get_settings()
    if settings.is_production:
        raise SystemExit("Refusing to seed Humana in production.")
    with SessionLocal() as db:
        seed_reference_data(db)
        admin = db.scalar(select(User).where(User.role == "admin").order_by(User.created_at))
        if not admin:
            raise SystemExit("No admin user. Start the API once so the bootstrap admin is created.")
        result = seed_humana(db, admin)
        print(result)


if __name__ == "__main__":
    main()
