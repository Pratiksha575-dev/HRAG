from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import chat_service, db
from .config import get_settings
from .routers import (access_requests, account_requests, admin, analytics, audit_view, auth, chat, coprojects, cowork, documents,
                      grants, notifications, org, overview, projects)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    db.init_pool(s.database_url)
    with db.connection() as conn:
        db.apply_migrations(conn, s.migrations_dir)
    chat_service.warm_models()
    yield
    db.close_pool()


def create_app() -> FastAPI:
    app = FastAPI(title="HRAG API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=get_settings().cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth.router)
    app.include_router(org.router)
    app.include_router(projects.router)
    app.include_router(documents.router)
    app.include_router(chat.router)
    app.include_router(grants.router)
    app.include_router(access_requests.router)
    app.include_router(audit_view.router)
    app.include_router(admin.router)
    app.include_router(account_requests.router)
    app.include_router(overview.router)
    app.include_router(coprojects.router)
    app.include_router(cowork.router)
    app.include_router(notifications.router)
    app.include_router(analytics.router)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


app = create_app()
