"""Do corrections help? Extract each CORD receipt alone, then with the other corrected ones as examples.

The answer key is CORD's own labels. Fields it does not label count as absent: shop names and dates
are blurred in the images. Runs in this process, on the tuning split unless told otherwise.
"""

from __future__ import annotations

import argparse
import json

import pyarrow.parquet as pq
from run import CACHE, HERE, SPLITS, receipts

from openfields.engines.llm import connect
from openfields.engines.ocr.rapid import RapidOCREngine
from openfields.evaluate import summarise
from openfields.pipeline.extract import extract
from openfields.pipeline.prompt import render_text
from openfields.pipeline.read import read_document
from openfields.pipeline.trace import parse_number
from openfields.projects.examples import as_printed, choose
from openfields.projects.templates import TEMPLATES

FIELDS = TEMPLATES["receipt"]


def full_truth(raw: str, basic: dict) -> dict:
    def first(v):
        return first(v[0]) if isinstance(v, list) and v else v

    menu = json.loads(raw)["gt_parse"].get("menu") or []
    items = []
    for m in menu if isinstance(menu, list) else [menu]:
        if (
            isinstance(m, dict)
            and (amount := parse_number(first(m.get("price")) or "")) is not None
        ):
            items.append(
                {
                    "description": str(first(m.get("nm"))),
                    "quantity": parse_number(first(m.get("cnt")) or "", measure=True),
                    "unit_price": parse_number(first(m.get("unitprice")) or ""),
                    "amount": amount,
                }
            )
    return {**{f.name: None for f in FIELDS}, **basic, "line_items": items}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("--count", type=int, default=24)
    p.add_argument("--split", choices=list(SPLITS), default="dev")
    a = p.parse_args()
    docs = receipts(a.count, a.split)
    raw = pq.read_table(CACHE / f"cord-{a.split}.parquet", columns=["ground_truth"])
    raw = raw.slice(SPLITS[a.split][1], a.count)["ground_truth"].to_pylist()
    ocr, llm = RapidOCREngine(), connect(a.model)
    read = [read_document(path, ocr) for path, _ in docs]
    truth = [full_truth(r, basic) for r, (_, basic) in zip(raw, docs, strict=True)]
    pool = [
        (str(i), render_text(d.lines), as_printed(t, FIELDS, d.lines))
        for i, (d, t) in enumerate(zip(read, truth, strict=True))
    ]
    plain, helped, cells = [], [], []
    for i, (d, t) in enumerate(zip(read, truth, strict=True)):
        one = extract(d, FIELDS, llm).data
        chosen = choose(pool[i][1], [e for e in pool if e[0] != str(i)])
        two = extract(d, FIELDS, llm, [(x, y) for _, x, y in reversed(chosen)]).data
        plain.append((t, one))
        helped.append((t, two))
        cells.append({"file": docs[i][0].name, "want": t, "alone": one, "with_examples": two})
    result = {
        "model": a.model,
        "split": a.split,
        "documents": a.count,
        "alone": summarise(FIELDS, plain),
        "with_examples": summarise(FIELDS, helped),
    }
    print(json.dumps(result))
    result["answers"] = cells
    folder = HERE / "results" if a.split == "test" else CACHE
    folder.mkdir(exist_ok=True)
    (folder / f"refine-{a.model.split('/')[-1].replace(':', '-')}.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
