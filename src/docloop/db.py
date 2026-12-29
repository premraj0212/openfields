"""All stored state: one SQLite file and one folder of uploaded documents."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, slug TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  fields TEXT NOT NULL, model TEXT NOT NULL, created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  filename TEXT NOT NULL, file TEXT NOT NULL, status TEXT NOT NULL,
  document TEXT, result TEXT, predicted TEXT, error TEXT,
  created TEXT NOT NULL, approved TEXT
);
CREATE INDEX IF NOT EXISTS documents_by_project ON documents(project_id, created);
CREATE INDEX IF NOT EXISTS documents_by_status ON documents(status, created);
"""


class NotFound(LookupError):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def new_id() -> str:
    return uuid.uuid4().hex


class Store:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.files = self.folder / "files"
        self.files.mkdir(parents=True, exist_ok=True)
        self.folder.chmod(0o700)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.folder / "docloop.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(SCHEMA)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock, self._db:
            yield self._db

    def one(self, sql: str, *args: Any) -> dict[str, Any]:
        with self._lock:
            row = self._db.execute(sql, args).fetchone()
        if row is None:
            raise NotFound
        return _decode(row)

    def all(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        with self._lock:
            return [_decode(r) for r in self._db.execute(sql, args).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # Projects

    def add_project(self, name: str, fields: list[dict], model: str) -> dict[str, Any]:
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "project"
        with self.tx() as db:
            taken = {r["slug"] for r in db.execute("SELECT slug FROM projects")}
            slug, n = base, 2
            while slug in taken:
                slug, n = f"{base}-{n}", n + 1
            db.execute(
                "INSERT INTO projects VALUES (?,?,?,?,?,?)",
                (new_id(), slug, name, json.dumps(fields), model, now()),
            )
        return self.project(slug)

    def project(self, slug: str) -> dict[str, Any]:
        return self.one("SELECT * FROM projects WHERE slug=?", slug)

    def project_by_id(self, project_id: str) -> dict[str, Any]:
        return self.one("SELECT * FROM projects WHERE id=?", project_id)

    def projects(self) -> list[dict[str, Any]]:
        return self.all(
            """SELECT p.*, COUNT(d.id) AS documents,
                      COALESCE(SUM(d.status='approved'),0) AS approved,
                      COALESCE(SUM(d.status='review'),0) AS waiting
               FROM projects p LEFT JOIN documents d ON d.project_id=p.id
               GROUP BY p.id ORDER BY p.created DESC"""
        )

    def update_project(self, slug: str, **values: Any) -> dict[str, Any]:
        with self.tx() as db:
            for key in ("name", "model", "fields"):
                if key in values:
                    value = json.dumps(values[key]) if key == "fields" else values[key]
                    db.execute(f"UPDATE projects SET {key}=? WHERE slug=?", (value, slug))
        return self.project(slug)

    def delete_project(self, slug: str) -> None:
        project = self.project(slug)
        files = self.all("SELECT file FROM documents WHERE project_id=?", project["id"])
        with self.tx() as db:
            db.execute("DELETE FROM projects WHERE id=?", (project["id"],))
        for f in files:
            (self.files / f["file"]).unlink(missing_ok=True)

    # Documents

    def add_document(self, project_id: str, filename: str, content: bytes) -> dict[str, Any]:
        doc_id = new_id()
        # The name on disk never comes from the upload; only its checked suffix is kept.
        file = doc_id + Path(filename).suffix.lower()
        (self.files / file).write_bytes(content)
        with self.tx() as db:
            db.execute(
                "INSERT INTO documents (id, project_id, filename, file, status, created)"
                " VALUES (?,?,?,?,?,?)",
                (doc_id, project_id, Path(filename).name[:200], file, "queued", now()),
            )
        return self.document(doc_id)

    def document(self, doc_id: str) -> dict[str, Any]:
        return self.one("SELECT * FROM documents WHERE id=?", doc_id)

    def documents(self, project_id: str, status: str | None = None) -> list[dict[str, Any]]:
        where, args = ("AND status=?", (project_id, status)) if status else ("", (project_id,))
        return self.all(
            f"SELECT * FROM documents WHERE project_id=? {where} ORDER BY created", *args
        )

    def set_status(self, doc_id: str, status: str, error: str | None = None) -> None:
        with self.tx() as db:
            db.execute("UPDATE documents SET status=?, error=? WHERE id=?", (status, error, doc_id))

    def save_prediction(self, doc_id: str, document: dict, result: dict) -> None:
        with self.tx() as db:
            db.execute(
                "UPDATE documents SET status='review', document=?, result=?, predicted=?,"
                " error=NULL, approved=NULL WHERE id=?",
                (json.dumps(document), json.dumps(result), json.dumps(result["data"]), doc_id),
            )

    def save_correction(self, doc_id: str, result: dict, approve: bool) -> None:
        with self.tx() as db:
            db.execute(
                "UPDATE documents SET result=?, status=?, approved=? WHERE id=?",
                (
                    json.dumps(result),
                    "approved" if approve else "review",
                    now() if approve else None,
                    doc_id,
                ),
            )

    def delete_document(self, doc_id: str) -> None:
        doc = self.document(doc_id)
        with self.tx() as db:
            db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
        (self.files / doc["file"]).unlink(missing_ok=True)

    # The queue is the documents table itself, so it survives a restart.

    def requeue_interrupted(self) -> None:
        with self.tx() as db:
            db.execute("UPDATE documents SET status='queued' WHERE status='processing'")

    def take_next(self) -> dict[str, Any] | None:
        with self.tx() as db:
            row = db.execute(
                "UPDATE documents SET status='processing' WHERE id=("
                "SELECT id FROM documents WHERE status='queued' ORDER BY created LIMIT 1)"
                " RETURNING *"
            ).fetchone()
        return _decode(row) if row else None


_JSON_COLUMNS = {"fields", "document", "result", "predicted", "snapshot"}


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    return {
        k: json.loads(row[k]) if k in _JSON_COLUMNS and row[k] is not None else row[k]
        for k in row.keys()  # noqa: SIM118 - sqlite3.Row iterates over values
    }
