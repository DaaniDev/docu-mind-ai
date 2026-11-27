import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import chat, documents, index, system
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    for d in (settings.upload_dir, settings.index_dir, settings.cache_dir):
        d.mkdir(parents=True, exist_ok=True)
    logger.info("Starting %s in %s mode", settings.app_name, settings.environment)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)
    app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(system.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(index.router, prefix="/api")
    app.include_router(chat.router, prefix="/api")

    # Hosts probe /health, and a browser visit to the bare API address (which is what wakes
    # some sleeping free containers) should get a page rather than a 404.
    @app.get("/health", include_in_schema=False)
    def root_health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, str]:
        return {"app": settings.app_name, "status": "ok", "docs": "/docs", "health": "/api/health"}

    return app


app = create_app()
