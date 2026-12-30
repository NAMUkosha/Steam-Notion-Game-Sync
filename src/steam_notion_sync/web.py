from __future__ import annotations

from .manual import preview_manual, execute_manual
import secrets
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from .settings import DEFAULT_PATH, load_settings, save_settings
from .artwork import preview_artwork, apply_artwork
from .tags import preview_tags, apply_tags
from .family import MAX_BYTES, export_bookmarklet, parse_export, build_family_preview, public_preview, apply_family
from .updates import CATEGORIES, prepare_updates, public_updates, apply_updates
from .notion import NotionClient, plain_text
from .query_control import QueryCancelled, QueryControl, controlled_queries, checkpoint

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
    artwork_preview: list | None = None
    tags_preview: list | None = None
    family_preview: dict | None = None
    updates_preview: dict | None = None
    updates_retry: dict | None = None
    updates_job: dict | None = None
    query_control: QueryControl | None = None
    manual_busy: bool = False
    library: SteamLibrary | None = None
    notion_token: str = ""
    steam_credentials: SteamCredentials | None = None
    target: NotionTarget | None = None
    preview: SyncPreview | None = None
    job: JobState | None = None
    lock: threading.Lock = field(default_factory=threading.Lock)


class ManualRequest(BaseModel):
    app_ids: str


class UpdateCheckRequest(BaseModel):
    categories: list[str]
    scan_mode: Literal["quick", "full", "cached"] = "cached"


class QueryCancelRequest(BaseModel):
    job_id: str


class QueryPauseRequest(BaseModel):
    job_id: str
    paused: bool


class SteamRequest(BaseModel):
    api_key: str
    profile_url: str


class NotionRequest(BaseModel):
    token: str
    target_url: str
    target_mode: str


def _safe_error(error: Exception) -> str:
    message = str(error).strip()
    return message if message else "Operation failed. Check your inputs and network connection."


def create_app(state: AppState | None = None, *, settings_path: Path = DEFAULT_PATH):
    runtime = state or AppState()
    assets = Path(__file__).with_name("web_assets")
    templates = Jinja2Templates(directory=str(assets / "templates"))
    app = FastAPI(title="Syncade", docs_url=None, redoc_url=None)
    app.mount("/static", StaticFiles(directory=str(assets / "static")), name="static")
    app.state.runtime = runtime

    def authorize(x_session_token: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_session_token, runtime.session_token):
            raise HTTPException(status_code=403, detail="This local session has expired. Restart the app.")

    def saved():
        try:
            return load_settings(settings_path)
        except RuntimeError as error:
            raise HTTPException(status_code=400, detail=str(error)) from None

    @app.get("/api/settings")
    def settings(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        data = saved()
        return {
            "configured": bool(data.get("steam_key") and data.get("steam_url") and data.get("notion_token") and (data.get("notion_url") or data.get("data_source_id"))),
            "steam_url": data.get("steam_url", ""),
            "notion_url": data.get("notion_url", ""),
            "notion_title": data.get("notion_title", ""),
            "game_count": data.get("game_count"),
            "has_steam_key": bool(data.get("steam_key")),
            "has_notion_token": bool(data.get("notion_token")),
            "has_data_source": bool(data.get("data_source_id")),
            "steam_ready": bool(data.get("steam_key") and data.get("steam_url")),
            "notion_ready": bool(data.get("notion_token") and (data.get("notion_url") or data.get("data_source_id"))),
        }

    @app.post("/api/settings/save")
    def save_connections(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if not runtime.steam_credentials or not runtime.target or not runtime.notion_token:
            raise HTTPException(status_code=409, detail="Verify Steam and Notion before saving.")
        data = {
            "steam_key": runtime.steam_credentials.api_key,
            "steam_url": runtime.steam_credentials.profile_url,
            "notion_token": runtime.notion_token,
            "notion_url": "https://www.notion.so/" + runtime.target.database_id.replace("-", ""),
            "data_source_id": runtime.target.data_source_id,
            "notion_title": runtime.target.title,
            "game_count": len(runtime.library.games) if runtime.library else None,
        }
        if not runtime.target.database_id:
            data["notion_url"] = ""
        try:
            save_settings(settings_path, data)
        except OSError:
            raise HTTPException(status_code=500, detail="Could not save settings. Check write permissions for the project folder.") from None
        return {"saved": True}

    @app.post("/api/settings/connect")
    def connect_saved(steam: bool = True, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
            raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
        data = saved()
        try:
            credentials = SteamCredentials(data["steam_key"], data["steam_url"]) if steam else None
            library = resolve_steam_library(credentials) if credentials else None
            target = saved_target(data)
        except KeyError:
            raise HTTPException(status_code=409, detail="Complete Setup and save your connections first.") from None
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.steam_credentials = credentials
        runtime.library = library
        runtime.target = target
        runtime.notion_token = data["notion_token"]
        runtime.preview = None
        runtime.artwork_preview = None
        runtime.tags_preview = None
        runtime.family_preview = None
        runtime.updates_preview = None
        runtime.updates_retry = None
        runtime.updates_job = None
        return {"title": target.title, "database_id": target.database_id,
                "game_count": len(library.games) if library else None}

    def saved_target(data):
        if data.get("notion_url"):
            return prepare_notion_target(NotionCredentials(data["notion_token"], data["notion_url"], "connect"))
        source_id = data["data_source_id"]
        details = NotionClient(data["notion_token"]).retrieve_data_source(source_id)
        return NotionTarget(details.get("parent", {}).get("database_id", ""), source_id, plain_text(details.get("title")) or "Steam library")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"session_token": runtime.session_token, "family_export_bookmarklet": export_bookmarklet()},
        )

    @app.post("/api/steam/validate")
    def validate_steam(body: SteamRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
            raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
        try:
            key = body.api_key.strip() or saved().get("steam_key", "")
            credentials = SteamCredentials(key, body.profile_url)
            library = resolve_steam_library(credentials)
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.library = library
        runtime.steam_credentials = credentials
        runtime.preview = None
        runtime.family_preview = None
        runtime.updates_preview = None
        runtime.updates_retry = None
        runtime.updates_job = None
        return {
            "steam_id": library.steam_id,
            "game_count": len(library.games),
            "total_hours": library.total_hours,
        }

    @app.post("/api/notion/prepare")
    def prepare_notion(body: NotionRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
            raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
        if body.target_mode not in ("create", "connect"):
            raise HTTPException(status_code=400, detail="Invalid Notion destination mode.")
        try:
            notion_token = body.token.strip() or saved().get("notion_token", "")
            if not body.target_url.strip() and body.target_mode == "connect":
                data = saved() | {"notion_token": notion_token}
                target = saved_target(data)
            else:
                target = prepare_notion_target(
                    NotionCredentials(notion_token, body.target_url, body.target_mode)  # type: ignore[arg-type]
                )
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        runtime.manual_preview = None
        runtime.artwork_preview = None
        runtime.tags_preview = None
        runtime.family_preview = None
        runtime.updates_preview = None
        runtime.updates_retry = None
        runtime.updates_job = None
        runtime.notion_token = notion_token
        runtime.target = target
        runtime.preview = None
        return asdict(target)

    @app.get('/api/updates/status')
    def updates_status(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            return {'job':dict(runtime.updates_job) if runtime.updates_job else None,
                    'retry_available':bool(runtime.updates_retry and (runtime.updates_retry['operations'] or runtime.updates_retry.get('schema', {}).get('changes'))),
                    'preview':public_updates(runtime.updates_preview) if runtime.updates_preview is not None else None}

    @app.post('/api/updates/pause')
    def pause_query(body: QueryPauseRequest, x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            job=runtime.updates_job
            if (not job or job['id']!=body.job_id or job['mode']!='check'
                    or job['status']!='running' or runtime.query_control is None):
                raise HTTPException(status_code=409, detail='There is no active query to pause or resume.')
            job['paused']=body.paused
            if body.paused:
                runtime.query_control.pause()
            else:
                runtime.query_control.resume()
            return {'job':dict(job)}

    @app.post('/api/updates/cancel')
    def cancel_query(body: QueryCancelRequest, x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            job = runtime.updates_job
            if not job or job['id'] != body.job_id or job['mode'] != 'check':
                raise HTTPException(status_code=409, detail='There is no matching check to cancel.')
            if job['status'] not in ('running', 'cancelling', 'completed', 'failed'):
                raise HTTPException(status_code=409, detail='This check cannot be cancelled.')
            runtime.updates_preview = None
            runtime.updates_retry = None
            if runtime.query_control is not None:
                job.update(status='cancelling', paused=False, task='Cancelling check', name='')
                runtime.query_control.cancel()
                return {'job': dict(job)}
            runtime.updates_job = None
            return {'job': None}

    def check_progress(task, current, total, name):
        checkpoint()
        with runtime.lock:
            job=runtime.updates_job
            for index,label in enumerate(job.get('stages', [])):
                if task.lower().startswith(label.lower()):
                    job['stage']=index+1
                    break
            job.update(task=task, current=current, total=total, name=name)

    def finish_check(games, token, target, categories, api_key, steam_id, background, scan_mode="cached"):
        control = runtime.query_control if background else None
        try:
            with controlled_queries(control):
                checkpoint()
                client=NotionClient(token)
                pages=client.query_pages(target.data_source_id)
                schema=client.retrieve_data_source(target.data_source_id)['properties'] if set(categories)&{'prices','achievements'} else None
                plan=prepare_updates(games,pages,categories,api_key=api_key,steam_id=steam_id,
                                     progress=check_progress if background else None,schema=schema,scan_mode=scan_mode)
                checkpoint()
            with runtime.lock:
                if control is not None and control.cancelled.is_set():
                    raise QueryCancelled()
                runtime.updates_preview=plan
                if background:
                    runtime.updates_job.update(status='completed', task='Check completed', name='',
                                               current=runtime.updates_job['total'], paused=False, stage=len(runtime.updates_job.get('stages', [])))
            return public_updates(plan)
        except QueryCancelled:
            return None
        except Exception as error:
            detail=str(error) if isinstance(error,ValueError) else 'Could not finish checking updates. Check your connection and try again.'
            if background:
                with runtime.lock:
                    if not (control is not None and control.cancelled.is_set()):
                        runtime.updates_job.update(status='failed', error=detail)
            else:
                raise HTTPException(status_code=400, detail=detail) from None
        finally:
            with runtime.lock:
                if control is not None and control.cancelled.is_set():
                    runtime.updates_job=None
                    runtime.updates_preview=None
                    runtime.updates_retry=None
                runtime.manual_busy=False
                runtime.query_control=None

    @app.post('/api/updates/check')
    def check_updates(body: UpdateCheckRequest, background: bool = False, x_session_token: str = Header(default='')):
        authorize(x_session_token)
        if not body.categories or set(body.categories)-CATEGORIES.keys():
            raise HTTPException(status_code=400, detail='Select at least one supported update type.')
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status=='running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if not runtime.target or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Connect Notion in Setup first.')
            if set(body.categories)&{'games','activity','achievements'} and runtime.library is None:
                raise HTTPException(status_code=409, detail='Connect Steam in Setup to check games, playtime and achievements.')
            runtime.manual_busy=True
            runtime.updates_preview=None
            runtime.updates_retry=None
            token,target=runtime.notion_token,runtime.target
            games=runtime.library.games if runtime.library else []
            api_key=runtime.steam_credentials.api_key if runtime.steam_credentials else ''
            steam_id=runtime.library.steam_id if runtime.library else ''
            if background:
                runtime.query_control=QueryControl()
                stages=['Reading Notion records']
                if set(body.categories)&{'games','activity'}:
                    stages.append('Checking games & details')
                stages += ['Checking ' + CATEGORIES[key].lower() for key in ('artwork','tags','prices','achievements') if key in body.categories]
                runtime.updates_job={'id':secrets.token_urlsafe(12),'mode':'check','status':'running',
                                     'task':'Reading Notion records','current':0,'total':0,'name':'','error':'','paused':False,'stages':stages,'stage':1,'scan_mode':body.scan_mode,'categories':body.categories}
        if background:
            job_id=runtime.updates_job['id']
            threading.Thread(target=finish_check,args=(games,token,target,body.categories,api_key,steam_id,True,body.scan_mode),daemon=True).start()
            return {'job_id':job_id}
        return finish_check(games,token,target,body.categories,api_key,steam_id,False,body.scan_mode)

    def apply_progress(current, total, result, task):
        with runtime.lock:
            job=runtime.updates_job
            job.update(current=current,total=total)
            if task:
                job['task']=task
            if result:
                if result['kind']=='schema_updated':
                    job['schema_updated']=result['count']
                    return
                job['rows']=job.get('rows',[])+[result]
                kind=result['kind']
                if kind=='failed':
                    job['failures']=job['failures']+[result]
                else:
                    job[kind]=job.get(kind,0)+1

    def finish_apply(plan, token, target, background):
        try:
            rows=apply_updates(plan,NotionClient(token),target,progress=apply_progress) if background else apply_updates(plan,NotionClient(token),target)
            failed_keys={row.get('key') for row in rows if row['kind']=='failed'}
            retry_plan={**plan,'operations':[op for op in plan['operations'] if op.get('key') in failed_keys]}
            with runtime.lock:
                runtime.updates_retry=retry_plan if retry_plan['operations'] else None
                if background:
                    runtime.updates_job.update(status='completed', task='Updates completed', rows=rows,
                                               current=len(plan['operations']))
            return {'rows':rows}
        except Exception as error:
            with runtime.lock:
                completed=runtime.updates_job.get('rows',[]) if background else []
                successful={row.get('key') for row in completed if row['kind']!='failed'}
                runtime.updates_retry={**plan,'operations':[op for op in plan['operations'] if op.get('key') not in successful]}
                if background:
                    reported={row.get('key') for row in completed}
                    remaining=[{'key':op.get('key'),'name':op.get('name','Unknown game'),'kind':'failed',
                                'message':'Not applied. Retry this item.'} for op in plan['operations'] if op.get('key') not in reported]
                    rows=completed+remaining
                    runtime.updates_job.update(status='failed',current=len(plan['operations']),rows=rows,
                        failures=[row for row in rows if row['kind']=='failed'],
                        error=str(error) if isinstance(error,ValueError) else 'Could not complete updates. Retry the remaining items when your connection is ready.')
            if not background:
                raise HTTPException(status_code=400, detail='Could not complete updates. Retry failed items when your connection is ready.') from None
        finally:
            with runtime.lock:
                runtime.manual_busy=False

    @app.post('/api/updates/apply')
    def confirm_updates(background: bool = False, retry: bool = False, x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status=='running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            plan=runtime.updates_retry if retry else runtime.updates_preview
            if plan is None or not runtime.target or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Run Check updates before confirming changes.')
            runtime.updates_preview=None
            runtime.updates_retry=None
            runtime.manual_busy=True
            token,target=runtime.notion_token,runtime.target
            if background:
                runtime.updates_job={'id':secrets.token_urlsafe(12),'mode':'apply','status':'running',
                    'task':'Preparing updates','current':0,'total':len(plan['operations']),
                    'created':0,'updated':0,'skipped':0,'failures':[],'error':''}
        if background:
            threading.Thread(target=finish_apply,args=(plan,token,target,True),daemon=True).start()
            return {'job_id':runtime.updates_job['id']}
        return finish_apply(plan,token,target,False)

    @app.post("/api/preview")
    def preview(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
            if runtime.library is None or runtime.target is None or not runtime.notion_token:
                raise HTTPException(status_code=409, detail="Connect Steam and Notion first.")
            runtime.manual_busy = True
            runtime.preview = None
        try:
            if runtime.steam_credentials:
                runtime.library = resolve_steam_library(runtime.steam_credentials)
            result = preview_sync(runtime.library, runtime.notion_token, runtime.target)
            runtime.preview = result
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        finally:
            runtime.manual_busy = False
        return result.as_counts() | {"total": len(result.actions), "items": [
            {"app_id": action.game.app_id, "name": action.game.name,
             "kind": action.kind, "store_url": action.game.store_url, "changes": action.changes}
            for action in result.actions if action.kind != "unchanged"
        ]}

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
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="A sync is already running.")
            if runtime.preview is None or runtime.target is None or not runtime.notion_token:
                raise HTTPException(status_code=409, detail="Preview changes before syncing.")
            # Consume the preview atomically, and keep this job's inputs independent
            # of later connection/setup changes. Retries must get a fresh preview.
            preview_data, token, target = runtime.preview, runtime.notion_token, runtime.target
            runtime.preview = None
            job = JobState(id=secrets.token_urlsafe(12))
            job.total = preview_data.count("create") + preview_data.count("update")
            job.unchanged = preview_data.count("unchanged")
            runtime.job = job
        threading.Thread(
            target=run_job,
            args=(job, preview_data, token, target),
            daemon=True,
        ).start()
        return {"job_id": job.id}

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: str, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.job is None or runtime.job.id != job_id:
                raise HTTPException(status_code=404, detail="Sync job not found.")
            return asdict(runtime.job)

    @app.post("/api/manual/preview")
    def manual_preview(body: ManualRequest, x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
            if runtime.target is None or not runtime.notion_token:
                raise HTTPException(status_code=409, detail="Connect Notion first.")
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

    @app.post('/api/family/preview')
    async def import_family(request: Request, x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if not runtime.library or not runtime.target or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Connect your saved Steam and Notion accounts first.')
            runtime.manual_busy = True
            runtime.family_preview = None
            steam_id = runtime.library.steam_id
            token, target = runtime.notion_token, runtime.target
        try:
            content = bytearray()
            async for chunk in request.stream():
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    raise HTTPException(status_code=413, detail='Choose a Steam family export smaller than 10 MB.')
            games = await run_in_threadpool(parse_export, bytes(content), steam_id)
            def prepare():
                pages = NotionClient(token).query_pages(target.data_source_id)
                return build_family_preview(games, pages)
            result = await run_in_threadpool(prepare)
            runtime.family_preview = result
            return public_preview(result)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from None
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail='Could not compare the export with Notion. Check your connection and preview again.') from None
        finally:
            runtime.manual_busy = False

    @app.post('/api/family/apply')
    def confirm_family(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if runtime.family_preview is None or runtime.target is None or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Import and preview a family file before confirming.')
            preview = runtime.family_preview
            runtime.family_preview = None
            runtime.manual_busy = True
            token, target = runtime.notion_token, runtime.target
        try:
            return {'rows': apply_family(preview, NotionClient(token), target)}
        except Exception:
            raise HTTPException(status_code=400, detail='Could not apply this import. Preview the file again before retrying.') from None
        finally:
            runtime.manual_busy = False

    @app.post('/api/tags/preview')
    def check_tags(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if not runtime.target or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Connect Notion first.')
            runtime.manual_busy = True
            runtime.tags_preview = None
        try:
            pages = NotionClient(runtime.notion_token).query_pages(runtime.target.data_source_id)
            runtime.tags_preview = preview_tags(pages, runtime.library.games if runtime.library else [])
            return {'rows': runtime.tags_preview}
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        finally:
            runtime.manual_busy = False

    @app.post('/api/tags/apply')
    def fill_tags(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if runtime.tags_preview is None:
                raise HTTPException(status_code=409, detail='Check tags before confirming changes.')
            runtime.manual_busy = True
            rows = runtime.tags_preview
            runtime.tags_preview = None
        try:
            return {'rows': apply_tags(rows, NotionClient(runtime.notion_token))}
        finally:
            runtime.manual_busy = False

    @app.post('/api/artwork/preview')
    def check_artwork(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if not runtime.target or not runtime.notion_token:
                raise HTTPException(status_code=409, detail='Connect Notion first.')
            runtime.manual_busy = True
            runtime.artwork_preview = None
        try:
            pages = NotionClient(runtime.notion_token).query_pages(runtime.target.data_source_id)
            runtime.artwork_preview = preview_artwork(pages, runtime.library.games if runtime.library else [])
            return {'rows': runtime.artwork_preview}
        except Exception as error:
            raise HTTPException(status_code=400, detail=_safe_error(error)) from None
        finally:
            runtime.manual_busy = False

    @app.post('/api/artwork/apply')
    def repair_artwork(x_session_token: str = Header(default='')):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == 'running'):
                raise HTTPException(status_code=409, detail='Wait for the current operation to finish.')
            if runtime.artwork_preview is None:
                raise HTTPException(status_code=409, detail='Check artwork before confirming repairs.')
            runtime.manual_busy = True
            rows = runtime.artwork_preview
            runtime.artwork_preview = None
        try:
            return {'rows': apply_artwork(rows, NotionClient(runtime.notion_token))}
        finally:
            runtime.manual_busy = False

    @app.post("/api/manual/apply")
    def manual_apply(x_session_token: str = Header(default="")):
        authorize(x_session_token)
        with runtime.lock:
            if runtime.manual_busy or (runtime.job and runtime.job.status == "running"):
                raise HTTPException(status_code=409, detail="Wait for the current operation to finish.")
            if runtime.manual_preview is None or runtime.target is None:
                raise HTTPException(status_code=409, detail="Preview the games before applying changes.")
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
