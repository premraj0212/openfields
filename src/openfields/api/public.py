"""The published API: /v1, authenticated with a project's API key."""

from __future__ import annotations

import asyncio
import time
from typing import Annotated, Any

from fastapi import APIRouter, File, Header, HTTPException, Query, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from openfields.db import NotFound

WAIT_SECONDS = 120

router = APIRouter(prefix="/v1", tags=["extraction"])


def _project_for_key(request: Request, authorization: str | None) -> dict[str, Any]:
    scheme, _, key = (authorization or "").partition(" ")
    try:
        if scheme.lower() != "bearer":
            raise NotFound
        return request.app.state.store.project_for_key(key.strip())
    except NotFound:
        raise HTTPException(
            401, "Invalid API key", headers={"WWW-Authenticate": "Bearer"}
        ) from None


@router.post("/projects/{slug}/extract")
async def extract_document(
    slug: str,
    request: Request,
    response: Response,
    file: Annotated[UploadFile, File(description="PDF or image")],
    authorization: Annotated[str | None, Header()] = None,
    run_async: Annotated[bool, Query(alias="async", description="Return a job at once")] = False,
) -> dict[str, Any]:
    """Extract a document with the published version. Long ones return a job to check later."""
    from openfields.api.app import check_upload

    state = request.app.state
    project = await run_in_threadpool(_project_for_key, request, authorization)
    if project["slug"] != slug:
        raise HTTPException(401, "Invalid API key")
    content = await run_in_threadpool(check_upload, file, state.settings)
    try:
        version = state.store.active_version(project["id"])
    except NotFound:
        raise HTTPException(409, "This project has not been published") from None
    job = await run_in_threadpool(
        state.store.add_job, project["id"], version["id"], file.filename or "", content
    )
    state.worker.wake()
    give_up = time.monotonic() + (0 if run_async else WAIT_SECONDS)
    while job["status"] in ("queued", "processing") and time.monotonic() < give_up:
        await asyncio.sleep(0.05)
        job = await run_in_threadpool(state.store.job, job["id"], project["id"])
    if job["status"] in ("queued", "processing"):
        response.status_code = 202
    elif job["status"] == "failed":
        response.status_code = 422
    return _view(job)


@router.get("/jobs/{job_id}")
def get_job(
    job_id: str, request: Request, authorization: Annotated[str | None, Header()] = None
) -> dict[str, Any]:
    """Result of an extraction. Results are kept for 24 hours."""
    project = _project_for_key(request, authorization)
    return _view(request.app.state.store.job(job_id, project["id"]))


def _view(job: dict[str, Any]) -> dict[str, Any]:
    out = {"id": job["id"], "status": job["status"], "version": job["number"]}
    if job["status"] == "failed":
        out["error"] = job["error"]
    if job["result"]:
        r = job["result"]
        review = {k: f["reasons"] for k, f in r["fields"].items() if f["reasons"]}
        out |= {
            "data": r["data"],
            "needs_review": bool(review or r["error"] or r["warnings"]),
            "review": review,
            "warnings": r["warnings"] + ([r["error"]] if r["error"] else []),
        }
    return out
