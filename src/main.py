"""FastAPI application entry point for the IFM System."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.bootstrap import bootstrap_admin
from src.config import get_settings
from src.database import Base, SessionLocal, engine
from src.exceptions import AppError
from src.services.analytics.router import router as analytics_router
from src.services.assets.router import assets_router, plans_router
from src.services.auth.router import (
    audit_router,
    users_router,
)
from src.services.auth.router import (
    router as auth_router,
)
from src.services.facilities.router import bookings_router, facilities_router
from src.services.issues.router import issues_router, work_orders_router
from src.services.notifications.router import router as notifications_router

API_PREFIX = "/api/v1"


def create_app(*, init_db: bool = True) -> FastAPI:
    """Build the FastAPI application.

    ``init_db`` creates the database tables and bootstraps the optional
    administrator from environment variables. Tests pass ``False`` and provide
    their own database.
    """

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if init_db:
            Base.metadata.create_all(bind=engine)
            with SessionLocal() as db:
                bootstrap_admin(db)
        yield

    application = FastAPI(
        title=get_settings().app_name,
        version="1.0.0",
        description=(
            "REST API for facility bookings, issue and work-order management, "
            "asset and preventive maintenance tracking, in-app notifications, "
            "analytics and role-based access control."
        ),
        lifespan=lifespan,
    )

    @application.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )

    @application.get("/", tags=["meta"])
    def root() -> dict[str, str]:
        return {
            "service": get_settings().app_name,
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/health",
        }

    @application.get("/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    for router in (
        auth_router,
        users_router,
        audit_router,
        facilities_router,
        bookings_router,
        issues_router,
        work_orders_router,
        notifications_router,
        assets_router,
        plans_router,
        analytics_router,
    ):
        application.include_router(router, prefix=API_PREFIX)

    return application


app = create_app()
