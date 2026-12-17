from __future__ import annotations

import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core import errors
from app.core.config import get_settings
from app.core.db import SessionLocal

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("stratum")

# Routers are registered by module name so phases can be added incrementally.
ROUTER_MODULES = [
    "health", "auth", "users", "accounts",
    "ingestion", "pipeline", "presence", "catalog", "evidence", "knowledge",
    "intelligence", "agents", "whitespace", "pursuits", "ask", "reports", "admin",
]


def create_app(start_worker: bool | None = None) -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        from app.services.bootstrap import seed_reference_data
        with SessionLocal() as db:
            created = seed_reference_data(db)
            if created:
                log.info("seeded reference data: %s", created)
        worker = None
        if start_worker if start_worker is not None else settings.run_worker:
            from app.services.worker import Worker
            worker = Worker()
            worker.start()
        yield
        if worker:
            worker.stop()

    app = FastAPI(
        title="STRATUM AI API",
        version="0.1.0",
        description="Account Growth & Revenue Intelligence Platform. From Customer Intelligence to Revenue Acceleration.",
        lifespan=lifespan,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
    )
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["x-correlation-id", "content-disposition"])
    errors.install(app)

    for name in ROUTER_MODULES:
        try:
            mod = importlib.import_module(f"app.api.v1.{name}")
        except ModuleNotFoundError as e:
            if e.name == f"app.api.v1.{name}":
                continue  # phase not yet implemented
            raise
        app.include_router(mod.router, prefix="/api/v1")

    @app.middleware("http")
    async def security_headers(request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("x-content-type-options", "nosniff")
        resp.headers.setdefault("x-frame-options", "DENY")
        resp.headers.setdefault("referrer-policy", "no-referrer")
        return resp

    return app


app = create_app()
