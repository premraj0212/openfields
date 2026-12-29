"""Score local models on synthetic invoices and CORD receipts (CC-BY-4.0, downloaded, not redistributed)."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import time
from pathlib import Path

import httpx
import pyarrow.parquet as pq
from make_invoices import generate
from rapidfuzz import fuzz

from openfields.engines.llm.base import LLMError
from openfields.engines.llm.ollama import Ollama
from openfields.engines.ocr.rapid import RapidOCREngine
from openfields.pipeline.extract import extract
from openfields.pipeline.read import Document, read_document
from openfields.pipeline.trace import parse_number
from openfields.projects.templates import TEMPLATES

HERE = Path(__file__).parent
CACHE = HERE / ".cache"
CORD = "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/"
SPLITS = {  # file, rows to skip, invoice seed. Tune on dev; test is only for published numbers.
    "dev": ("validation-00000-of-00001-cc3c5779fe22e8ca.parquet", 0, 11),
    # The first 8 test receipts were looked at during development, so they are skipped.
    "test": ("test-00000-of-00001-9c204eb3f4e11791.parquet", 8, 2026),
}


def invoices(count: int, split: str) -> list[tuple[Path, dict]]:
    folder = CACHE / f"invoices-{split}-{count}"
    if not folder.exists():
        generate(folder, count, seed=SPLITS[split][2])
    return [
        (next(p for p in folder.glob(j.stem + ".*") if p != j), json.loads(j.read_text()))
        for j in sorted(folder.glob("*.json"))
    ]


def receipts(count: int, split: str) -> list[tuple[Path, dict]]:
    file = CACHE / f"cord-{split}.parquet"
    if not file.exists():
        CACHE.mkdir(exist_ok=True)
        with httpx.stream("GET", CORD + SPLITS[split][0], follow_redirects=True, timeout=120) as r:
            r.raise_for_status()
            with file.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
    out = []
    for n, row in enumerate(pq.read_table(file).slice(SPLITS[split][1], count).to_pylist()):
        path = CACHE / f"cord-{split}-{n:03d}.png"
        if not path.exists():
            path.write_bytes(row["image"]["bytes"])
        out.append((path, cord_truth(json.loads(row["ground_truth"])["gt_parse"])))
    return out


def cord_truth(gt: dict) -> dict:
    """Only what CORD labels. It has no merchant or date, so those are not scored."""

    def first(v):
        return first(v[0]) if isinstance(v, list) and v else v

    def section(name):
        return first(gt.get(name)) or {}

    truth = {}
    for name, value in (
        ("subtotal", section("sub_total").get("subtotal_price")),
        ("tax", section("sub_total").get("tax_price")),
        ("total", section("total").get("total_price")),
    ):
        if (number := parse_number(first(value) or "")) is not None:
            truth[name] = number
    menu = gt.get("menu") or []
    items = []
    for m in menu if isinstance(menu, list) else [menu]:
        if isinstance(m, dict) and (price := parse_number(first(m.get("price")) or "")) is not None:
            items.append({"description": str(first(m.get("nm"))), "amount": price})
    truth["line_items"] = items
    return truth


def same(want, got) -> bool:
    if want is None or got is None:
        return want is got
    if isinstance(want, int | float):
        return isinstance(got, int | float) and abs(want - got) < 0.005
    return " ".join(str(want).casefold().split()).strip(". ") == " ".join(
        str(got).casefold().split()
    ).strip(". ")


def matched_items(want: list[dict], got: list[dict]) -> int:
    left, hits = list(got), 0
    for w in want:
        for g in left:
            if (
                same(w["amount"], g.get("amount"))
                and fuzz.partial_ratio(
                    w["description"].casefold(), str(g.get("description")).casefold()
                )
                >= 80
            ):
                left.remove(g)
                hits += 1
                break
    return hits


def score(model: str, name: str, split: str, docs: list[tuple[Path, dict]], ocr) -> dict:
    fields = TEMPLATES["invoice" if name == "invoices" else "receipt"]
    llm = Ollama(model)
    right, seen, hits, wanted, returned = {}, {}, 0, 0, 0
    seconds, failures, wrong, caught, errors = [], [], 0, 0, 0
    for i, (path, truth) in enumerate(docs):
        cached = CACHE / "read" / f"{name}-{split}-{path.stem}.json"
        started = time.perf_counter()
        if cached.exists():
            saved = json.loads(cached.read_text())
            document, read_time = Document(**saved["document"]), saved["seconds"]
        else:
            document = read_document(path, ocr)
            read_time = time.perf_counter() - started
            cached.parent.mkdir(exist_ok=True)
            cached.write_text(json.dumps({"document": document.model_dump(), "seconds": read_time}))
        started = time.perf_counter()
        try:
            result = extract(document, fields, llm)
        except LLMError as e:
            if i == 0:
                raise SystemExit(f"{model} cannot run, so nothing was scored: {e}") from e
            errors += 1
            failures.append({"file": path.name, "error": str(e)})
            for k in truth:
                if k != "line_items":
                    seen[k] = seen.get(k, 0) + 1
            wanted += len(truth["line_items"])
            continue
        if i:  # the first call includes loading the model
            seconds.append(read_time + time.perf_counter() - started)
        for k, want in truth.items():
            if k == "line_items":
                continue
            seen[k] = seen.get(k, 0) + 1
            if same(want, result.data[k]):
                right[k] = right.get(k, 0) + 1
            else:
                wrong += 1
                flagged = bool(result.fields[k].reasons)
                caught += flagged
                failures.append(
                    {
                        "file": path.name,
                        "field": k,
                        "want": want,
                        "got": result.data[k],
                        "flagged": flagged,
                    }
                )
        got = result.data["line_items"]
        h = matched_items(truth["line_items"], got)
        hits, wanted, returned = hits + h, wanted + len(truth["line_items"]), returned + len(got)
        if h < len(truth["line_items"]):
            failures.append(
                {"file": path.name, "field": "line_items", "want": truth["line_items"], "got": got}
            )
    return {
        "model": model,
        "dataset": name,
        "split": split,
        "documents": len(docs),
        "field_accuracy": round(sum(right.values()) / sum(seen.values()), 4),
        "fields": {k: f"{right.get(k, 0)}/{n}" for k, n in seen.items()},
        "line_item_f1": round(2 * hits / (wanted + returned), 4) if wanted + returned else None,
        "wrong_values_flagged": f"{caught}/{wrong}",
        "errors": errors,
        "median_seconds": round(statistics.median(seconds), 1) if seconds else None,
        "failures": failures,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", nargs="+")
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--set", choices=["invoices", "receipts"], action="append")
    p.add_argument("--split", choices=list(SPLITS), default="dev")
    a = p.parse_args()
    ocr = RapidOCREngine()
    (HERE / "results").mkdir(exist_ok=True)
    for model in a.models:
        for name in a.set or ["invoices", "receipts"]:
            r = score(
                model,
                name,
                a.split,
                (invoices if name == "invoices" else receipts)(a.count, a.split),
                ocr,
            )
            r["machine"] = f"{platform.system()} {platform.machine()}"
            out = (
                HERE / "results" if a.split == "test" else CACHE
            ) / f"{model.replace(':', '-').replace('/', '-')}-{name}.json"
            out.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n")
            print(json.dumps({k: v for k, v in r.items() if k != "failures"}), flush=True)
