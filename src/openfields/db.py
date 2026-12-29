"""All stored state: one SQLite file and one folder of uploaded documents."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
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
  created TEXT NOT NULL, approved TEXT, attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS documents_by_project ON documents(project_id, created);
CREATE INDEX IF NOT EXISTS documents_by_status ON documents(status, created);
CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  number INTEGER NOT NULL, snapshot TEXT NOT NULL, active INTEGER NOT NULL, created TEXT NOT NULL,
  UNIQUE (project_id, number)
);
CREATE TABLE IF NOT EXISTS api_keys (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  name TEXT NOT NULL, hint TEXT NOT NULL, hash TEXT UNIQUE NOT NULL, created TEXT NOT NULL,
  last_used TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  version_id TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  file TEXT NOT NULL, status TEXT NOT NULL, result TEXT, error TEXT, created TEXT NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS jobs_by_status ON jobs(status, created);
CREATE TABLE IF NOT EXISTS evaluations (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  model TEXT NOT NULL, status TEXT NOT NULL, snapshot TEXT NOT NULL, done INTEGER NOT NULL,
  result TEXT, error TEXT, created TEXT NOT NULL
);
"""


MAX_ATTEMPTS = 3  # a document that keeps crashing the server must not loop forever
GAVE_UP = "Stopped after repeated crashes"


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
        self._db = sqlite3.connect(self.folder / "openfields.db", check_same_thread=False)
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
        files = self.all(
            "SELECT file FROM documents WHERE project_id=?"
            " UNION SELECT file FROM jobs WHERE project_id=?",
            project["id"],
            project["id"],
        )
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
            if status == "queued":  # asked for by a person, so start counting again
                db.execute("UPDATE documents SET attempts=0 WHERE id=?", (doc_id,))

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
            db.execute(
                "UPDATE documents SET status='failed', error=? WHERE status='processing'"
                " AND attempts>=?",
                (GAVE_UP, MAX_ATTEMPTS),
            )
            for table in ("documents", "jobs"):
                db.execute(
                    f"UPDATE {table} SET status='queued' WHERE status='processing' AND attempts<?",
                    (MAX_ATTEMPTS,),
                )
        for job in self.all("SELECT * FROM jobs WHERE status='processing'"):
            self.finish_job(job, error=GAVE_UP)

    def take_next(self) -> dict[str, Any] | None:
        with self.tx() as db:
            row = db.execute(
                "UPDATE documents SET status='processing', attempts=attempts+1 WHERE id=("
                "SELECT id FROM documents WHERE status='queued' ORDER BY created LIMIT 1)"
                " RETURNING *"
            ).fetchone()
        return _decode(row) if row else None

    # Published versions

    def add_version(self, project_id: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        with self.tx() as db:
            last = db.execute(
                "SELECT COALESCE(MAX(number),0) FROM versions WHERE project_id=?", (project_id,)
            ).fetchone()[0]
            db.execute("UPDATE versions SET active=0 WHERE project_id=?", (project_id,))
            db.execute(
                "INSERT INTO versions VALUES (?,?,?,?,1,?)",
                (new_id(), project_id, last + 1, json.dumps(snapshot), now()),
            )
        return self.active_version(project_id)

    def versions(self, project_id: str) -> list[dict[str, Any]]:
        return self.all(
            "SELECT * FROM versions WHERE project_id=? ORDER BY number DESC", project_id
        )

    def active_version(self, project_id: str) -> dict[str, Any]:
        return self.one("SELECT * FROM versions WHERE project_id=? AND active=1", project_id)

    def activate_version(self, project_id: str, number: int) -> None:
        self.one("SELECT id FROM versions WHERE project_id=? AND number=?", project_id, number)
        with self.tx() as db:
            db.execute(
                "UPDATE versions SET active=(number=?) WHERE project_id=?", (number, project_id)
            )

    # API keys. They are long and random, so a plain SHA-256 is enough to store them safely.

    def add_key(self, project_id: str, name: str) -> dict[str, Any]:
        key = "dl_" + secrets.token_urlsafe(32)
        key_id = new_id()
        with self.tx() as db:
            db.execute(
                "INSERT INTO api_keys VALUES (?,?,?,?,?,?,NULL)",
                (key_id, project_id, name, key[:7], _hash(key), now()),
            )
        return {"id": key_id, "name": name, "key": key}

    def keys(self, project_id: str) -> list[dict[str, Any]]:
        return self.all(
            "SELECT id, name, hint, created, last_used FROM api_keys WHERE project_id=?"
            " ORDER BY created",
            project_id,
        )

    def delete_key(self, project_id: str, key_id: str) -> None:
        with self.tx() as db:
            db.execute("DELETE FROM api_keys WHERE project_id=? AND id=?", (project_id, key_id))

    def project_for_key(self, key: str) -> dict[str, Any]:
        found = self.one("SELECT id, project_id FROM api_keys WHERE hash=?", _hash(key))
        with self.tx() as db:
            db.execute("UPDATE api_keys SET last_used=? WHERE id=?", (now(), found["id"]))
        return self.project_by_id(found["project_id"])

    # Jobs from the published API

    def add_job(self, project_id: str, version_id: str, filename: str, content: bytes) -> dict:
        job_id = new_id()
        file = job_id + Path(filename).suffix.lower()
        (self.files / file).write_bytes(content)
        with self.tx() as db:
            db.execute(
                "INSERT INTO jobs (id, project_id, version_id, file, status, created)"
                " VALUES (?,?,?,?,?,?)",
                (job_id, project_id, version_id, file, "queued", now()),
            )
        return self.job(job_id, project_id)

    def job(self, job_id: str, project_id: str) -> dict[str, Any]:
        return self.one(
            "SELECT j.*, v.number FROM jobs j JOIN versions v ON v.id=j.version_id"
            " WHERE j.id=? AND j.project_id=?",
            job_id,
            project_id,
        )

    def take_job(self) -> dict[str, Any] | None:
        with self.tx() as db:
            row = db.execute(
                "UPDATE jobs SET status='processing', attempts=attempts+1 WHERE id=("
                "SELECT id FROM jobs WHERE status='queued' ORDER BY created LIMIT 1) RETURNING *"
            ).fetchone()
        return _decode(row) if row else None

    def finish_job(self, job: dict, result: dict | None = None, error: str | None = None) -> None:
        """Store the outcome and delete the caller's file: the API keeps no documents."""
        (self.files / job["file"]).unlink(missing_ok=True)
        with self.tx() as db:
            db.execute(
                "UPDATE jobs SET status=?, result=?, error=? WHERE id=?",
                (
                    "failed" if error else "done",
                    json.dumps(result) if result else None,
                    error,
                    job["id"],
                ),
            )

    def forget_old_jobs(self, hours: int = 24) -> None:
        cutoff = (datetime.now(UTC) - timedelta(hours=hours)).isoformat(timespec="microseconds")
        with self.tx() as db:
            db.execute(
                "DELETE FROM jobs WHERE status IN ('done','failed') AND created<?", (cutoff,)
            )

    # Accuracy measurements, worked through one document at a time

    def add_evaluation(self, project_id: str, model: str, document_ids: list[str]) -> dict:
        eval_id = new_id()
        with self.tx() as db:
            db.execute(
                "INSERT INTO evaluations VALUES (?,?,?,'running',?,0,NULL,NULL,?)",
                (eval_id, project_id, model, json.dumps({"ids": document_ids, "pairs": []}), now()),
            )
        return self.one("SELECT * FROM evaluations WHERE id=?", eval_id)

    def evaluations(self, project_id: str) -> list[dict[str, Any]]:
        return self.all(
            "SELECT * FROM evaluations WHERE project_id=? ORDER BY created DESC", project_id
        )

    def running_evaluation(self) -> dict[str, Any] | None:
        found = self.all(
            "SELECT * FROM evaluations WHERE status='running' ORDER BY created LIMIT 1"
        )
        return found[0] if found else None

    def save_evaluation(
        self,
        eval_id: str,
        snapshot: dict,
        done: int,
        result: dict | None = None,
        error: str | None = None,
    ) -> None:
        status = "failed" if error else "done" if result else "running"
        with self.tx() as db:
            db.execute(
                "UPDATE evaluations SET snapshot=?, done=?, status=?, result=?, error=? WHERE id=?",
                (
                    json.dumps(snapshot),
                    done,
                    status,
                    json.dumps(result) if result else None,
                    error,
                    eval_id,
                ),
            )


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


_JSON_COLUMNS = {"fields", "document", "result", "predicted", "snapshot"}


def _decode(row: sqlite3.Row) -> dict[str, Any]:
    return {
        k: json.loads(row[k]) if k in _JSON_COLUMNS and row[k] is not None else row[k]
        for k in row.keys()  # noqa: SIM118 - sqlite3.Row iterates over values
    }
