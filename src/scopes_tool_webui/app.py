"""FastAPI application for the local Scopes Tool WebUI."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from threading import BoundedSemaphore
from typing import Any

from fastapi import Body, FastAPI, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Receive, Scope, Send
from scopes_tool_core import normalize_sequence_document

from . import __version__
from .command_catalog import command_catalog, model_catalog
from .command_validation import validate_job_request
from .desktop import (
    FolderOpenUnavailable,
    FolderSelectionUnavailable,
    open_directory_in_shell,
    select_directory_with_dialog,
)
from .jobs import TERMINAL_STATUSES, Job, JobManagerShuttingDown, job_manager
from .supported_devices import supported_devices_payload


PACKAGE_NAME = "scopes-tool-webui"
STATIC_DIR = Path(__file__).with_name("static")
# HTTP/1.1 browsers typically allow six connections per origin. Reserve
# capacity for REST controls and status recovery instead of filling all slots.
_job_event_slots = BoundedSemaphore(4)


class JobEventResponse(StreamingResponse):
    def __init__(self, job: Job, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.job = job

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not _job_event_slots.acquire(blocking=False):
            # Native EventSource closes on 503; the existing recovery path
            # reconciles status and retries SSE without submitting another job.
            self.job.reserve_monitor_recovery(capacity_rejected=True)
            response = Response(status_code=503, headers={"Cache-Control": "no-store"})
            await response(scope, receive, send)
            return
        try:
            await super().__call__(scope, receive, send)
        finally:
            _job_event_slots.release()


class NoStoreStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-store"
        return response


def _asset_version(filename: str) -> str:
    path = STATIC_DIR / filename
    if not path.exists():
        return "0"
    return str(path.stat().st_mtime_ns)


app = FastAPI(title="Scopes Tool WebUI")
app.mount("/static", NoStoreStaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> HTMLResponse:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace(
        "/static/styles.css",
        f"/static/styles.css?v={_asset_version('styles.css')}",
    )
    html = html.replace(
        "/static/app.js",
        f"/static/app.js?v={_asset_version('app.js')}",
    )
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {
        "status": "ok",
        "package": PACKAGE_NAME,
        "version": __version__,
    }


@app.get("/api/commands")
async def commands(include_hidden: bool = False) -> list[dict[str, Any]]:
    return command_catalog(include_hidden=include_hidden)


@app.get("/api/models")
async def models() -> list[dict[str, str]]:
    return model_catalog()


@app.get("/api/supported-devices")
async def supported_devices(backend: str = "system_visa") -> list[dict[str, str | list[str]]]:
    if backend not in {"system_visa", "@py"}:
        raise HTTPException(status_code=400, detail="backend must be system_visa or @py")
    return supported_devices_payload(backend)


@app.post("/api/sequence/validate")
async def validate_sequence(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        document = normalize_sequence_document(payload)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "document": document.to_json()}


@app.post("/api/sequence/validate-text")
async def validate_sequence_text(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    raw_text = payload.get("text")
    if not isinstance(raw_text, str):
        raise HTTPException(status_code=400, detail="text must be a string")
    try:
        # Use Core strict parser directly to keep lexical JSON contract centralized.
        from scopes_tool_core.sequence import parse_sequence_document

        document = parse_sequence_document(raw_text)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "document": document.to_json()}


@app.post("/api/pc-output/select-folder")
def select_pc_output_folder() -> dict[str, Any]:
    try:
        selected = select_directory_with_dialog()
    except FolderSelectionUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        detail = str(exc) or "folder selection dialog is unavailable"
        raise HTTPException(status_code=503, detail=detail) from exc
    if selected is None or not str(selected).strip():
        return {"selected": False, "folder_path": None}
    return {"selected": True, "folder_path": str(selected)}


@app.post("/api/pc-output/open-folder")
def open_pc_output_folder(payload: dict[str, Any] = Body(...)) -> dict[str, bool]:
    raw_path = payload.get("pc_output_dir", "data")
    if not isinstance(raw_path, str):
        raise HTTPException(status_code=400, detail="pc_output_dir must be a string")
    effective_path = raw_path.strip() or "data"
    try:
        open_directory_in_shell(Path(effective_path))
    except FolderOpenUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        detail = str(exc) or "folder opening is unavailable"
        raise HTTPException(status_code=503, detail=detail) from exc
    return {"ok": True}


@app.post("/api/jobs", status_code=202)
async def submit_job(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        request = validate_job_request(payload)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        job = job_manager.submit(request)
    except JobManagerShuttingDown as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"ok": True, "job_id": job.job_id, "status": job.status}


@app.get("/api/jobs/{job_id}")
async def get_job(
    job_id: str, after_sequence: int = 0, release_monitor: bool = True
) -> dict[str, Any]:
    job = job_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if not release_monitor:
        job.reserve_monitor_recovery()
    return job.to_payload(
        after_sequence=max(0, after_sequence), release_monitor=release_monitor
    )


@app.get("/api/jobs/{job_id}/events")
async def job_events(
    job_id: str,
    after_sequence: int = 0,
    last_event_id: str | None = Header(default=None),
) -> StreamingResponse:
    job = job_manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    cursor = max(0, after_sequence)
    if (
        last_event_id
        and len(last_event_id) <= 20
        and last_event_id.isascii()
        and last_event_id.isdecimal()
    ):
        cursor = max(cursor, int(last_event_id))

    async def events():
        sequence = cursor
        # Subscribe before taking the first snapshot so updates cannot be missed.
        with job.subscribe() as changed:
            while True:
                changed.clear()
                payload = job.to_payload(after_sequence=sequence, release_monitor=False)
                runtime = payload.get("monitor_runtime")
                if runtime is not None:
                    sequence = runtime["sequence"]
                data = json.dumps(jsonable_encoder(payload), allow_nan=False, separators=(",", ":"))
                yield f"id: {sequence}\ndata: {data}\n\n"
                if payload["status"] in TERMINAL_STATUSES:
                    return
                while not changed.is_set():
                    try:
                        await asyncio.wait_for(changed.wait(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"

    return JobEventResponse(
        job,
        content=events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str) -> dict[str, Any]:
    outcome = job_manager.cancel(job_id)
    if outcome is None:
        raise HTTPException(status_code=404, detail="Job not found")
    state, message, accepted = outcome
    if not accepted:
        raise HTTPException(status_code=409, detail=message)
    return {"ok": True, "status": state, "message": message}


@app.get("/api/jobs/{job_id}/artifacts/{name}")
async def get_artifact(job_id: str, name: str) -> FileResponse:
    artifact = job_manager.artifact_path(job_id, name)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")
    _job, path = artifact
    return FileResponse(path)
