from __future__ import annotations

from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from ticket_processor.api import routes_queue, routes_tickets
from ticket_processor.api.dependencies import get_settings, init_app_dependencies


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_app_dependencies()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Support Ticket Processor",
        version="0.1.0",
        description="AI-powered support ticket classification, extraction, drafting, and routing.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(routes_tickets.router, prefix="/api/v1")
    app.include_router(routes_queue.router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["health"])
    async def health() -> dict:
        settings = get_settings()
        return {"status": "ok", "model": settings.google_model}

    return app


app = create_app()

if __name__ == "__main__":
    uvicorn.run(
        "ticket_processor.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
