"""Build the model's input. Live extraction and training export both use this module."""

from __future__ import annotations

import json
from typing import Any

from openfields.pipeline.read import Line
from openfields.projects.fields import FieldDef

PAGE_COLUMNS = 100

INSTRUCTION = """Extract the fields below from the document text and return JSON.

Rules:
- Use only what the document says. If a value is not there, return null.
- Dates: YYYY-MM-DD.
- Copy numbers and text exactly as printed, for example "1,250.00".

Fields:
"""


def build_messages(
    fields: list[FieldDef],
    text: str,
    examples: list[tuple[str, dict[str, Any]]] = (),
    instruction: str | None = None,
) -> list[dict[str, str]]:
    messages = [{"role": "system", "content": instruction or instruction_for(fields)}]
    for example_text, answer in examples:
        messages.append({"role": "user", "content": example_text})
        messages.append({"role": "assistant", "content": dump_answer(answer)})
    messages.append({"role": "user", "content": text})
    return messages


def instruction_for(fields: list[FieldDef]) -> str:
    return INSTRUCTION + "\n".join(_describe(f) for f in fields)


def dump_answer(answer: dict[str, Any]) -> str:
    return json.dumps(answer, ensure_ascii=False)


# These must agree with the reply schema. If the prompt says "number" but the schema only accepts
# a string, the constrained model cannot write what it wants to and falls back to null.
_KINDS = {
    "text": "string",
    "number": "string, amount as printed",
    "date": "string, YYYY-MM-DD",
    "boolean": "true or false",
    "list": "array of objects",
}


def _describe(f: FieldDef, indent: str = "") -> str:
    head = f"{indent}- {f.name} ({_KINDS[f.type]})" + (
        f": {f.description}" if f.description else ""
    )
    return "\n".join([head, *(_describe(c, indent + "  ") for c in f.columns)])


def rows(lines: list[Line]) -> list[list[Line]]:
    """Group lines that sit on the same printed row, top to bottom, left to right."""
    result: list[list[Line]] = []
    for line in sorted(lines, key=lambda x: (x.page, x.middle)):
        if result and result[-1][-1].page == line.page:
            last = result[-1][-1]
            height = min(last.box[3] - last.box[1], line.box[3] - line.box[1])
            if line.middle - result[-1][0].middle < 0.6 * height:
                result[-1].append(line)
                continue
        result.append([line])
    return [sorted(r, key=lambda x: x.box[0]) for r in result]


def render_text(lines: list[Line]) -> str:
    """Plain text that keeps columns roughly where they are on the page."""
    out, page = [], 0
    for row in rows(lines):
        if row[0].page != page:
            page = row[0].page
            out.append(f"--- page {page + 1} ---")
        text = ""
        for line in row:
            target = int(line.box[0] * PAGE_COLUMNS)
            text += " " * (max(target - len(text), 2) if text else 0) + line.text
        out.append(text)
    return "\n".join(out)
