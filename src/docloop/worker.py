"""One background thread that reads and extracts queued documents in order."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from docloop.db import NotFound, Store
from docloop.engines.llm.base import LLM, LLMError
from docloop.pipeline.extract import extract
from docloop.pipeline.read import Document, OCREngine, UnreadableDocument, read_document
from docloop.projects.fields import FieldDef

log = logging.getLogger("docloop")


class Worker:
    def __init__(
        self, store: Store, ocr: OCREngine, llm_factory: Callable[[str], LLM], max_pages: int
    ):
        self.store, self.ocr, self.llm_factory, self.max_pages = store, ocr, llm_factory, max_pages
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, name="docloop-worker", daemon=True)

    def start(self) -> None:
        self.store.requeue_interrupted()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        self._thread.join(timeout=5)

    def wake(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            while not self._stop.is_set() and (doc := self.store.take_next()):
                self._process(doc)
            self._wake.wait(timeout=5)

    def _process(self, doc: dict) -> None:
        try:
            project = self.store.project_by_id(doc["project_id"])
            fields = [FieldDef(**f) for f in project["fields"]]
            if doc["document"]:  # already read; only the fields or model changed
                document = Document(**doc["document"])
            else:
                document = read_document(self.store.files / doc["file"], self.ocr, self.max_pages)
            result = extract(document, fields, self.llm_factory(project["model"]))
            self.store.save_prediction(doc["id"], document.model_dump(), result.model_dump())
        except (UnreadableDocument, LLMError) as e:
            self.store.set_status(doc["id"], "failed", str(e))
        except (NotFound, FileNotFoundError):
            pass  # deleted while waiting
        except Exception:
            log.exception("Document %s failed", doc["id"])
            self.store.set_status(doc["id"], "failed", "Unexpected error. See the server log.")
