"""The web server: JSON routes for the UI."""

from __future__ import annotations

import io
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from docloop import __version__
from docloop.db import NotFound, Store
from docloop.engines.llm.base import LLM
from docloop.pipeline.extract import assess, coerce
from docloop.pipeline.read import (
    IMAGE_SUFFIXES,
    Document,
    OCREngine,
    UnreadableDocument,
    render_page,
)
from docloop.projects.fields import FieldDef, unique_names
from docloop.projects.templates import TEMPLATES
from docloop.worker import Worker

ALLOWED_SUFFIXES = IMAGE_SUFFIXES | {".pdf"}


@dataclass
class Settings:
    data: Path = field(default_factory=lambda: Path.home() / ".docloop")
    max_pages: int = 10
    max_upload_mb: int = 25
    hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "[::1]")


Fields = Annotated[list[FieldDef], Field(min_length=1, max_length=60)]


class NewProject(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    model: str = Field(min_length=1, max_length=200)
    template: str | None = None
    fields: Fields | None = None

    @field_validator("fields")
    @classmethod
    def _unique(cls, v):
        return unique_names(v) if v else v


class ProjectChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    fields: Fields | None = None

    @field_validator("fields")
    @classmethod
    def _unique(cls, v):
        return unique_names(v) if v else v


class Correction(BaseModel):
    data: dict[str, Any]
    approve: bool = False


def create_app(
    settings: Settings | None = None,
    ocr: OCREngine | None = None,
    llm_factory: Callable[[str], LLM] | None = None,
) -> FastAPI:
    settings = settings or Settings()
    if ocr is None:
        from docloop.engines.ocr.rapid import RapidOCREngine

        ocr = RapidOCREngine()
    if llm_factory is None:
        from docloop.engines.llm import connect as llm_factory
    store = Store(settings.data)
    worker = Worker(store, ocr, llm_factory, settings.max_pages)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        worker.start()
        yield
        worker.stop()
        store.close()

    app = FastAPI(title="DocLoop", version=__version__, lifespan=lifespan)
    app.state.store, app.state.worker, app.state.settings = store, worker, settings

    @app.middleware("http")
    async def only_our_own_pages(request: Request, call_next):
        """Stop other websites open in the same browser from reaching this local server."""
        host = request.headers.get("host", "").rsplit(":", 1)
        name = host[0] if len(host) == 2 and host[1].isdigit() else request.headers.get("host", "")
        if name not in settings.hosts:
            return JSONResponse({"detail": "Unknown host"}, 400)
        # Browsers cannot add this header across sites without permission we never give.
        changes = request.method not in ("GET", "HEAD", "OPTIONS")
        if request.url.path.startswith("/api/") and changes and "x-docloop" not in request.headers:
            return JSONResponse({"detail": "Missing X-DocLoop header"}, 403)
        return await call_next(request)

    @app.exception_handler(NotFound)
    async def not_found(*_):
        return JSONResponse({"detail": "Not found"}, 404)

    @app.get("/api/templates")
    def templates() -> dict[str, list[FieldDef]]:
        return TEMPLATES

    @app.get("/api/projects")
    def projects():
        return store.projects()

    @app.post("/api/projects", status_code=201)
    def create_project(body: NewProject):
        if body.fields:
            fields = body.fields
        elif body.template in TEMPLATES:
            fields = TEMPLATES[body.template]
        else:
            raise HTTPException(422, "Choose a template or define at least one field")
        return store.add_project(body.name, [f.model_dump() for f in fields], body.model)

    @app.get("/api/projects/{slug}")
    def project(slug: str):
        return store.project(slug)

    @app.patch("/api/projects/{slug}")
    def change_project(slug: str, body: ProjectChange):
        store.project(slug)
        return store.update_project(slug, **body.model_dump(exclude_none=True))

    @app.delete("/api/projects/{slug}", status_code=204)
    def delete_project(slug: str):
        store.delete_project(slug)

    @app.get("/api/projects/{slug}/documents")
    def documents(slug: str):
        fields = store.project(slug)
        return [_summary(d) for d in store.documents(fields["id"])]

    @app.post("/api/projects/{slug}/documents", status_code=201)
    def upload(slug: str, files: Annotated[list[UploadFile], File()]):
        project = store.project(slug)
        ready = [(f.filename or "", check_upload(f, settings)) for f in files]
        added = [store.add_document(project["id"], name, content) for name, content in ready]
        worker.wake()
        return [_summary(d) for d in added]

    @app.get("/api/documents/{doc_id}")
    def document(doc_id: str):
        return _detail(store.document(doc_id))

    @app.put("/api/documents/{doc_id}")
    def correct(doc_id: str, body: Correction):
        doc = store.document(doc_id)
        if not doc["result"]:
            raise HTTPException(409, "This document has not been processed yet")
        fields = [FieldDef(**f) for f in store.project_by_id(doc["project_id"])["fields"]]
        result = assess(Document(**doc["document"]), fields, coerce(body.data, fields))
        store.save_correction(doc_id, result.model_dump(), body.approve)
        return _detail(store.document(doc_id))

    @app.post("/api/documents/{doc_id}/retry", status_code=202)
    def retry(doc_id: str):
        if store.document(doc_id)["status"] in ("queued", "processing"):
            raise HTTPException(409, "Already in progress")
        store.set_status(doc_id, "queued")
        worker.wake()

    @app.delete("/api/documents/{doc_id}", status_code=204)
    def delete_document(doc_id: str):
        store.delete_document(doc_id)

    @app.get("/api/documents/{doc_id}/pages/{page}")
    def page_image(doc_id: str, page: int):
        doc = store.document(doc_id)
        try:
            image = render_page(store.files / doc["file"], page)
        except (UnreadableDocument, FileNotFoundError) as e:
            raise HTTPException(404, "No such page") from e
        out = io.BytesIO()
        image.save(out, "PNG")
        return Response(out.getvalue(), media_type="image/png")

    return app


def check_upload(file: UploadFile, settings: Settings) -> bytes:
    if Path(file.filename or "").suffix.lower() not in ALLOWED_SUFFIXES:
        raise HTTPException(415, f"{file.filename}: only PDF and image files are supported")
    limit = settings.max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"{file.filename} is larger than {settings.max_upload_mb} MB")
    return content


def _summary(d: dict[str, Any]) -> dict[str, Any]:
    fields = (d["result"] or {}).get("fields", {})
    flagged = sum(bool(f["reasons"]) for f in fields.values())
    keep = ("id", "filename", "status", "error", "created", "approved")
    return {**{k: d[k] for k in keep}, "flagged": flagged}


def _detail(d: dict[str, Any]) -> dict[str, Any]:
    result, document = d["result"] or {}, d["document"] or {}
    return {
        **_summary(d),
        "project_id": d["project_id"],
        "error": d["error"] or result.get("error"),
        "data": result.get("data"),
        "fields": result.get("fields", {}),
        "warnings": result.get("warnings", []),
        "predicted": d["predicted"],
        "lines": document.get("lines", []),
        "pages": document.get("pages_read", 0),
    }
