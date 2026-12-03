"""FastAPI application entrypoint registering routers, middleware, and lifespan hooks."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import auth, components, excel, orders, reports, requests
from app.core.config import get_settings
from app.core.security import get_qr_signing_keys
from app.services.realtime import realtime_manager

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize QR asymmetric signing keypair and bind asyncio loop for WebSockets."""
    get_qr_signing_keys()
    realtime_manager.set_loop(asyncio.get_running_loop())
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Enterprise QR-Based Component Inventory & Delivery Tracking System "
        "with offline-first PWA QR verification and idempotent synchronization."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": settings.app_name}


app.include_router(auth.router, prefix="/api")
app.include_router(components.router, prefix="/api")
app.include_router(requests.router, prefix="/api")
app.include_router(orders.router, prefix="/api")
app.include_router(excel.router, prefix="/api")
app.include_router(reports.router, prefix="/api")
