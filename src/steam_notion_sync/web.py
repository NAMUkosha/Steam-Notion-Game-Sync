from __future__ import annotations

from .manual import preview_manual, execute_manual
import secrets
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from .service import (
    NotionCredentials,
    NotionTarget,
    SteamCredentials,
    SteamLibrary,
    SyncPreview,
    execute_sync,
    prepare_notion_target,
    preview_sync,
    resolve_steam_library,
)


@dataclass
class JobState:
    id: str
    status: str = "running"
    current: int = 0
    total: int = 0
    created: int = 0
    updated: int = 0
    unchanged: int = 0
    failures: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""


@dataclass
class AppState:
    session_token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    manual_preview: list | None = None
    manual_busy: bool = False
    library: SteamLibrary | None = None
    notion_token: str = ""
    target: NotionTarget | None = None
    preview: SyncPreview | None = None
    job: JobState | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class ManualRequest(BaseModel):
    app_ids: str


class SteamRequest(BaseModel):
    api_key: str
    profile_url: str


class NotionRequest(BaseModel):
    token: str
    target_url: str
    target_mode: str


def _safe_error(error: Exception) -> str:
    message = str(error).strip()
    return message if message else "操作失败，请检查输入和网络连接。"


def create_app(state: AppState | None = None):
    runtime = state or AppState()
    assets = Path(__file__).with_name("web_assets")
    templates = Jinja2Templates(directory=str(assets / "templates"))
    app = FastAPI(title="Steam–Notion Game Sync", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(assets / "static")), name="static")
    app.state.runtime = runtime

    def authorize(x_session_token: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_session_token, runtime.session_token):
            raise HTTPException(status_code=403, detail="本地会话已失效，请重新启动应用。")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"session_token": runtime.session_token},
        )

    @app.post("/api/steam/validate")
    def validate_steam(body: SteamRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        try:
            library = resolve_steam_library(SteamCredentials(body.api_key, body.profile_url))
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.library = library
        runtime.preview = None
        return {
            "steam_id": library.steam_id,
            "game_count": len(library.games),
            "total_hours": library.total_hours,
        }

    @app.post("/api/notion/prepare")
    def prepare_notion(body: NotionRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
            raise HTTPException(status_code=409, detail="请等待当前操作完成。")
        if body.target_mode not in ("create", "connect"):
            raise HTTPException(status_code=400, detail="Notion 目标模式无效。")
        try:
            target = prepare_notion_target(
                NotionCredentials(body.token, body.target_url, body.target_mode)  # type: ignore[arg-type]
            )
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.manual_preview = None
        runtime.notion_token = body.token
        runtime.target = target
        runtime.preview = None
        return asdict(target)

    @app.post("/api/preview")
    def preview(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.library is None or runtime.target is None or not runtime.notion_token:
            raise HTTPException(status_code=409, detail="请先完成 Steam 和 Notion 设置。")
        try:
            result = preview_sync(runtime.library, runtime.notion_token, runtime.target)
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.preview = result
        return result.as_counts() | {"total": len(result.actions)}

    def run_job(job: JobState, preview_data: SyncPreview, token: str, target: NotionTarget) -> None:
        def on_progress(current: int, total: int, result) -> None:
            with runtime.lock:
                job.current = current
                job.total = total
                job.created = result.created
                job.updated = result.updated
                job.unchanged = result.unchanged
                job.failures = list(result.failures)

        try:
            result = execute_sync(preview_data, token, target, on_progress)
            with runtime.lock:
                job.status = "completed"
                job.created = result.created
                job.updated = result.updated
                job.unchanged = result.unchanged
                job.failures = list(result.failures)
        except Exception as error:
            with runtime.lock:
                job.status = "failed"
                job.error = _safe_error(error)

    @app.post("/api/sync")
    def start_sync(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.preview is None or runtime.target is None or not runtime.notion_token:
            raise HTTPException(status_code=409, detail="请先生成同步预览。")
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="已有同步任务正在运行。")
            job = JobState(id=secrets.token_urlsafe(12))
            job.total = runtime.preview.count("create") + runtime.preview.count("update")
            job.unchanged = runtime.preview.count("unchanged")
            runtime.job = job
        threading.Thread(
            target=run_job,
            args=(job, runtime.preview, runtime.notion_token, runtime.target),
            daemon=True,
        ).start()
        return {"job_id": job.id}

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.job is None or runtime.job.id != job_id:
                raise HTTPException(status_code=404, detail="找不到该同步任务。")
            return asdict(runtime.job)

    @app.post("/api/manual/preview")
    def manual_preview(body: ManualRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="请等待当前操作完成。")
            if runtime.target is None or not runtime.notion_token:
                raise HTTPException(status_code=409, detail="请先连接 Notion。")
            runtime.manual_busy = True
            runtime.manual_preview = None
        try:
            rows = preview_manual(body.app_ids, runtime.notion_token, runtime.target)
            runtime.manual_preview = rows
            return {"rows": rows}
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        finally:
            runtime.manual_busy = False

    @app.post("/api/manual/apply")
    def manual_apply(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="请等待当前操作完成。")
            if runtime.manual_preview is None or runtime.target is None:
                raise HTTPException(status_code=409, detail="请先生成手动添加预览。")
            runtime.manual_busy = True
            rows = runtime.manual_preview
            runtime.manual_preview = None
        try:
            return {"rows": execute_manual(rows, runtime.notion_token, runtime.target)}
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        finally:
            runtime.manual_busy = False

    return app


def run_web(host: str = "127.0.0.1", port: int = 8765, *, open_browser: bool = True) -> None:
    import uvicorn
    import webbrowser

    app = create_app()
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(f"http://{host}:{port}/")).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")
