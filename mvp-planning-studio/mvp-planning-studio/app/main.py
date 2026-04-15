from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from app.database import init_db, list_generations, save_generation
from app.schemas import GenerationHistoryResponse, GenerationRecord, IdeaPayload
from app.services.generator import generate_plan
from app.settings import Settings
from app.settings import settings as default_settings

BASE_DIR = Path(__file__).resolve().parent



def _plan_to_markdown(item: GenerationRecord) -> list[str]:
    result = item.result
    lines = [
        f"## {item.idea}",
        f"- Engine: {item.meta.engine}",
        f"- Provider attempted: {'yes' if item.meta.provider_attempted else 'no'}",
        f"- Product type: {result.product_type}",
        f"- Created: {item.created_at.isoformat() if item.created_at else 'unknown'}",
    ]
    if item.meta.fallback_message:
        lines.append(f"- Fallback note: {item.meta.fallback_message}")

    lines.extend(
        [
            "",
            "### Summary",
            result.summary,
            "",
            "### Scope now",
            *[f"- {scope_item}" for scope_item in result.scope_now],
            "",
            "### Scope later",
            *[f"- {scope_item}" for scope_item in result.scope_later],
            "",
            "### Key risks",
            *[f"- {risk}" for risk in result.risks],
            "",
            "### Endpoints",
            *[
                f"- `{endpoint.method} {endpoint.path}` — {endpoint.description}"
                for endpoint in result.endpoints
            ],
            "",
        ]
    )
    return lines



def create_app(settings_override: Settings | None = None) -> FastAPI:
    app_settings = settings_override or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app_settings.db_path)
        app.state.settings = app_settings
        yield

    app = FastAPI(title=app_settings.app_title, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            "index.html",
            {
                "request": request,
                "app_title": app_settings.app_title,
                "provider_enabled": app_settings.provider_enabled,
            },
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": app_settings.app_slug,
            "provider_enabled": app_settings.provider_enabled,
            "timestamp": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        }

    @app.post("/api/generate", response_model=GenerationRecord)
    def generate(payload: IdeaPayload) -> GenerationRecord:
        idea = payload.idea.strip()
        if not idea:
            raise HTTPException(status_code=400, detail="Idea is required")

        meta, result = generate_plan(idea, app_settings)
        generation_id = save_generation(app_settings.db_path, idea, meta, result)
        return GenerationRecord(id=generation_id, idea=idea, meta=meta, result=result)

    @app.get("/api/history", response_model=GenerationHistoryResponse)
    def history(limit: int = Query(default=10, ge=1, le=50)) -> GenerationHistoryResponse:
        return GenerationHistoryResponse(items=list_generations(app_settings.db_path, limit=limit))

    @app.get("/api/export.md", response_class=PlainTextResponse)
    def export_markdown(limit: int = Query(default=1, ge=1, le=20)) -> str:
        items = list_generations(app_settings.db_path, limit=limit)
        if not items:
            raise HTTPException(status_code=404, detail="No generations available for export")

        lines: list[str] = ["# MVP planning export", ""]
        for item in items:
            lines.extend(_plan_to_markdown(item))

        return "\n".join(lines)

    return app


app = create_app()
