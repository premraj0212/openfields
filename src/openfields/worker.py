"""One background thread that reads and extracts queued documents in order."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from openfields.db import NotFound, Store
from openfields.engines import llm as engines
from openfields.engines.llm.base import LLM, LLMError
from openfields.evaluate import summarise
from openfields.pipeline.extract import Extraction, extract
from openfields.pipeline.prompt import render_text
from openfields.pipeline.read import Document, OCREngine, UnreadableDocument, read_document
from openfields.projects.examples import Example, as_printed, choose, withhold_untraced
from openfields.projects.fields import FieldDef

log = logging.getLogger("openfields")


class Worker:
    def __init__(
        self, store: Store, ocr: OCREngine, llm_factory: Callable[[str], LLM], max_pages: int
    ):
        self.store, self.ocr, self.llm_factory, self.max_pages = store, ocr, llm_factory, max_pages
        self._wake, self._stop = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, name="openfields-worker", daemon=True)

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
            try:
                self.store.forget_old_jobs()
                while not self._stop.is_set() and self._step():
                    pass
            except Exception:  # keep serving; the next wake-up tries again
                log.exception("Worker error")
            self._wake.wait(timeout=5)

    def _step(self) -> bool:
        """Do one document's work. API callers go first, accuracy measurements last."""
        if job := self.store.take_job():
            self._answer(job)
        elif doc := self.store.take_next():
            self._process(doc)
        elif evaluation := self.store.running_evaluation():
            self._measure(evaluation)
        else:
            return False
        return True

    def _process(self, doc: dict) -> None:
        try:
            project = self.store.project_by_id(doc["project_id"])
            fields = [FieldDef(**f) for f in project["fields"]]
            if doc["document"]:  # already read; only the fields or model changed
                document = Document(**doc["document"])
            else:
                document = read_document(self.store.files / doc["file"], self.ocr, self.max_pages)
            pool = [e for e in example_pool(self.store, project["id"], fields) if e[0] != doc["id"]]
            result = self._extract(document, fields, project["model"], pool)
            self.store.save_prediction(doc["id"], document.model_dump(), result.model_dump())
        except (UnreadableDocument, LLMError) as e:
            self.store.set_status(doc["id"], "failed", str(e))
        except (NotFound, FileNotFoundError):
            pass  # deleted while waiting
        except Exception:
            log.exception("Document %s failed", doc["id"])
            self.store.set_status(doc["id"], "failed", "Unexpected error. See the server log.")

    def _answer(self, job: dict) -> None:
        try:
            snap = self.store.one("SELECT * FROM versions WHERE id=?", job["version_id"])[
                "snapshot"
            ]
            document = read_document(self.store.files / job["file"], self.ocr, snap["max_pages"])
            fields = [FieldDef(**f) for f in snap["fields"]]
            result = self._extract(
                document, fields, snap["model"], snap["examples"], snap["instruction"]
            )
            if snap["examples"]:
                result = withhold_untraced(result, fields, document)
            if snap["digest"] and engines.digest(snap["model"]) != snap["digest"]:
                result.warnings.append("The model has changed since this version was published.")
            self.store.finish_job(job, result.model_dump())
        except UnreadableDocument:
            self.store.finish_job(job, error="This file could not be opened")
        except LLMError as e:  # details such as server addresses are for the owner, not the caller
            log.warning("Job %s: %s", job["id"], e)
            self.store.finish_job(job, error="The model could not process this document")
        except Exception:
            log.exception("Job %s failed", job["id"])
            self.store.finish_job(job, error="Unexpected error. See the server log.")

    def _measure(self, evaluation: dict) -> None:
        """Extract one approved document twice: alone, then with the others as examples."""
        state, done = evaluation["snapshot"], evaluation["done"]
        try:
            project = self.store.project_by_id(evaluation["project_id"])
            fields = [FieldDef(**f) for f in project["fields"]]
            if done < len(state["ids"]):
                try:
                    doc = self.store.document(state["ids"][done])
                except NotFound:
                    doc = None  # deleted since the measurement began
                if doc and doc["status"] == "approved":
                    document = Document(**doc["document"])
                    pool = example_pool(self.store, project["id"], fields)
                    pool = [e for e in pool if e[0] != doc["id"]]
                    plain = self._extract(document, fields, evaluation["model"], []).data
                    helped = (
                        self._extract(document, fields, evaluation["model"], pool).data
                        if pool
                        else plain
                    )
                    state["pairs"].append([doc["result"]["data"], plain, helped])
                done += 1
            result = None
            if done >= len(state["ids"]):
                pairs = state["pairs"]
                result = {
                    "documents": len(pairs),
                    "plain": summarise(fields, [(p[0], p[1]) for p in pairs]),
                    "with_examples": summarise(fields, [(p[0], p[2]) for p in pairs]),
                }
            self.store.save_evaluation(evaluation["id"], state, done, result)
        except NotFound:
            pass  # project deleted
        except LLMError as e:
            self.store.save_evaluation(evaluation["id"], state, done, error=str(e))
        except Exception:
            log.exception("Evaluation %s failed", evaluation["id"])
            message = "Unexpected error. See the server log."
            self.store.save_evaluation(evaluation["id"], state, done, error=message)

    def _extract(
        self,
        document: Document,
        fields: list[FieldDef],
        model: str,
        pool: list[Example],
        instruction: str | None = None,
    ) -> Extraction:
        chosen = choose(render_text(document.lines), pool)
        examples = [(text, answer) for _, text, answer in reversed(chosen)]  # best one last
        return extract(document, fields, self.llm_factory(model), examples, instruction)


def example_pool(store: Store, project_id: str, fields: list[FieldDef]) -> list[Example]:
    pool = []
    for d in store.documents(project_id, "approved"):
        lines = Document(**d["document"]).lines
        pool.append((d["id"], render_text(lines), as_printed(d["result"]["data"], fields, lines)))
    return pool
