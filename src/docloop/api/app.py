"""The web server: JSON routes for the UI."""

from __future__ import annotations

import base64
import io
import secrets
import zipfile
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from docloop import __version__
from docloop.api import public
from docloop.db import NotFound, Store
from docloop.engines import llm as engines
from docloop.engines.llm.base import LLM
from docloop.export import training_files
from docloop.pipeline.extract import assess, coerce
from docloop.pipeline.prompt import instruction_for
from docloop.pipeline.read import (
    IMAGE_SUFFIXES,
    Document,
    OCREngine,
    UnreadableDocument,
    render_page,
)
from docloop.projects.fields import FieldDef, unique_names
from docloop.projects.templates import TEMPLATES
from docloop.worker import Worker, example_pool

ALLOWED_SUFFIXES = IMAGE_SUFFIXES | {".pdf"}
MAX_EVALUATED = 30


@dataclass
class Settings:
    data: Path = field(default_factory=lambda: Path.home() / ".docloop")
    max_pages: int = 10
    max_upload_mb: int = 25
    hosts: tuple[str, ...] = ("127.0.0.1", "localhost", "[::1]")
    password: str | None = None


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


class Publish(BaseModel):
    examples: bool = True


class NewKey(BaseModel):
    name: str = Field(min_length=1, max_length=100)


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
        llm_factory = engines.connect
    store = Store(settings.data)
    worker = Worker(store, ocr, llm_factory, settings.max_pages)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        worker.start()
        yield
        worker.stop()
        store.close()

    app = FastAPI(
        title="DocLoop", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.state.store, app.state.worker, app.state.settings = store, worker, settings

    @app.middleware("http")
    async def only_our_own_pages(request: Request, call_next):
        """Stop other websites open in the same browser from reaching this local server."""
        host = request.headers.get("host", "").rsplit(":", 1)
        name = host[0] if len(host) == 2 and host[1].isdigit() else request.headers.get("host", "")
        if settings.password:  # reachable by any name on the network, so ask who is calling
            if not request.url.path.startswith("/v1/") and not _knows(request, settings.password):
                headers = {"WWW-Authenticate": 'Basic realm="DocLoop"'}
                return JSONResponse({"detail": "Password required"}, 401, headers)
        elif name not in settings.hosts:
            return JSONResponse({"detail": "Unknown host"}, 400)
        # Browsers cannot add this header across sites without permission we never give.
        changes = request.method not in ("GET", "HEAD", "OPTIONS")
        if request.url.path.startswith("/api/") and changes and "x-docloop" not in request.headers:
            return JSONResponse({"detail": "Missing X-DocLoop header"}, 403)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(NotFound)
    async def not_found(*_):
        return JSONResponse({"detail": "Not found"}, 404)

    app.include_router(public.router)

    @app.get("/api/models")
    def models():
        return engines.installed()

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

    @app.get("/api/projects/{slug}/versions")
    def versions(slug: str):
        return [_version(v) for v in store.versions(store.project(slug)["id"])]

    @app.post("/api/projects/{slug}/versions", status_code=201)
    def publish(slug: str, body: Publish | None = None):
        project = store.project(slug)
        fields = [FieldDef(**f) for f in project["fields"]]
        snapshot = {
            "fields": project["fields"],
            "instruction": instruction_for(fields),
            "model": project["model"],
            "digest": engines.digest(project["model"]) if llm_factory is engines.connect else None,
            "max_pages": settings.max_pages,
            "examples": example_pool(store, project["id"], fields)
            if body is None or body.examples
            else [],
        }
        return _version(store.add_version(project["id"], snapshot))

    @app.post("/api/projects/{slug}/versions/{number}/activate", status_code=204)
    def activate(slug: str, number: int):
        store.activate_version(store.project(slug)["id"], number)

    @app.get("/api/projects/{slug}/keys")
    def keys(slug: str):
        return store.keys(store.project(slug)["id"])

    @app.post("/api/projects/{slug}/keys", status_code=201)
    def add_key(slug: str, body: NewKey):
        return store.add_key(store.project(slug)["id"], body.name)

    @app.delete("/api/projects/{slug}/keys/{key_id}", status_code=204)
    def delete_key(slug: str, key_id: str):
        store.delete_key(store.project(slug)["id"], key_id)

    @app.get("/api/projects/{slug}/evaluations")
    def evaluations(slug: str):
        return [
            {
                **{
                    k: e[k] for k in ("id", "model", "status", "result", "error", "created", "done")
                },
                "of": len(e["snapshot"]["ids"]),
            }
            for e in store.evaluations(store.project(slug)["id"])
        ]

    @app.post("/api/projects/{slug}/evaluations", status_code=202)
    def evaluate(slug: str):
        project = store.project(slug)
        approved = store.documents(project["id"], "approved")
        if not approved:
            raise HTTPException(409, "Approve at least one document first")
        latest = sorted(approved, key=lambda d: d["approved"], reverse=True)[:MAX_EVALUATED]
        store.add_evaluation(project["id"], project["model"], [d["id"] for d in latest])
        worker.wake()

    @app.get("/api/projects/{slug}/export")
    def export(slug: str):
        project = store.project(slug)
        approved = store.documents(project["id"], "approved")
        if not approved:
            raise HTTPException(409, "Approve at least one document first")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            files = training_files([FieldDef(**f) for f in project["fields"]], approved)
            for name, text in files.items():
                z.writestr(name, text)
        headers = {"Content-Disposition": f'attachment; filename="{slug}-training.zip"'}
        return Response(out.getvalue(), media_type="application/zip", headers=headers)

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

    @app.get("/docs", include_in_schema=False)
    def api_reference():  # served from this machine, so it also works offline
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title="DocLoop API",
            swagger_js_url="/swagger/swagger-ui-bundle.js",
            swagger_css_url="/swagger/swagger-ui.css",
            swagger_favicon_url="data:,",
        )

    for route in app.routes:
        if getattr(route, "path", "").startswith("/api/"):
            route.include_in_schema = False

    static = Path(__file__).parent.parent / "static"
    if static.is_dir():  # built from web/
        app.mount("/", StaticFiles(directory=static, html=True))
    return app


def _knows(request: Request, password: str) -> bool:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    try:
        given = base64.b64decode(value).decode().partition(":")[2] if scheme == "Basic" else ""
    except ValueError:
        return False
    return secrets.compare_digest(given.encode(), password.encode())


def _version(v: dict[str, Any]) -> dict[str, Any]:
    s = v["snapshot"]
    return {
        "number": v["number"],
        "active": bool(v["active"]),
        "created": v["created"],
        "model": s["model"],
        "fields": [f["name"] for f in s["fields"]],
        "examples": len(s["examples"]),
    }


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
    data = (d["result"] or {}).get("data") or {}
    values = {k: v for k, v in data.items() if not isinstance(v, list)}  # tables stay in the detail
    return {**{k: d[k] for k in keep}, "flagged": flagged, "values": values}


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
