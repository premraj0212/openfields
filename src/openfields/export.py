"""Approved documents as chat-format training data for a fine-tuning tool."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from openfields.pipeline.prompt import build_messages, dump_answer, render_text
from openfields.pipeline.read import Line
from openfields.projects.examples import as_printed
from openfields.projects.fields import FieldDef


def training_files(fields: list[FieldDef], documents: list[dict[str, Any]]) -> dict[str, str]:
    """About 80/10/10 by document. The same documents always land in the same order."""
    ordered = sorted(documents, key=lambda d: hashlib.sha256(d["id"].encode()).digest())
    held = max(1, len(ordered) // 10) if len(ordered) >= 3 else 0
    parts = {
        "test.jsonl": ordered[:held],
        "valid.jsonl": ordered[held : 2 * held],
        "train.jsonl": ordered[2 * held :],
    }
    files = {name: "".join(_row(fields, d) for d in docs) for name, docs in parts.items()}
    files["fields.json"] = json.dumps([f.model_dump() for f in fields], indent=2) + "\n"
    return files


def _row(fields: list[FieldDef], doc: dict[str, Any]) -> str:
    lines = [Line(**x) for x in doc["document"]["lines"]]
    messages = build_messages(fields, render_text(lines))
    answer = dump_answer(as_printed(doc["result"]["data"], fields, lines))
    messages.append({"role": "assistant", "content": answer})
    return json.dumps({"messages": messages}, ensure_ascii=False) + "\n"
