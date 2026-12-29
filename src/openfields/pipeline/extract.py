"""Document in, checked values out."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from openfields.engines.llm.base import LLM
from openfields.pipeline.checks import check_field, check_rules
from openfields.pipeline.prompt import build_messages, render_text
from openfields.pipeline.read import Document
from openfields.pipeline.trace import is_iso_date, parse_dates, parse_number, trace
from openfields.projects.fields import FieldDef, empty_values, json_schema


class FieldResult(BaseModel):
    value: Any = None
    lines: list[int] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    data: dict[str, Any]
    fields: dict[str, FieldResult]
    warnings: list[str] = Field(default_factory=list)
    error: str | None = None

    @property
    def needs_review(self) -> bool:
        return bool(self.error or self.warnings or any(f.reasons for f in self.fields.values()))


class BadReply(ValueError):
    pass


def extract(
    document: Document,
    fields: list[FieldDef],
    llm: LLM,
    examples: list[tuple[str, dict[str, Any]]] = (),
    instruction: str | None = None,
) -> Extraction:
    data, error = None, None
    if not document.lines:
        error = "No text was found in this document."
    else:
        messages = build_messages(fields, render_text(document.lines), examples, instruction)
        schema = json_schema(fields, printed=True)
        for _ in range(2):
            reply = llm.complete(messages, schema)
            try:
                data = parse_reply(reply, fields)
                break
            except BadReply as e:
                error = f"The model did not return usable JSON: {e}"
                messages = [
                    *messages,
                    {"role": "assistant", "content": reply[:2000]},
                    {
                        "role": "user",
                        "content": f"That was not valid ({e}). Return only the JSON object.",
                    },
                ]
    if data is not None:
        error = None
    return assess(document, fields, data or empty_values(fields), error)


def assess(
    document: Document, fields: list[FieldDef], data: dict[str, Any], error: str | None = None
) -> Extraction:
    """Trace and check values, whether a model or a person supplied them."""
    results = {}
    for f in fields:
        value = data.get(f.name)
        if f.type == "list":  # show where the rows are, by their text columns
            cells = [row.get(c.name) for row in value or [] for c in f.columns if c.type == "text"]
            found = sorted({i for cell in cells for i in trace(cell, "text", document.lines)})
        else:
            found = trace(value, f.type, document.lines, f.name)
        reasons = check_field(value, f.type, f.required, found, document.lines)
        results[f.name] = FieldResult(value=value, lines=found, reasons=reasons)
    for name, reason in check_rules(data).items():
        results[name].reasons.append(reason)
    return Extraction(data=data, fields=results, warnings=document.warnings, error=error)


def is_measure(f: FieldDef) -> bool:
    """Fields where three decimals are normal ("1.500 kg"), so they are not thousands."""
    return any(m in f.name for m in ("quantity", "qty", "weight", "hours", "rate", "percent"))


def parse_reply(reply: str, fields: list[FieldDef]) -> dict[str, Any]:
    start, end = reply.find("{"), reply.rfind("}")
    try:
        raw = json.loads(reply[start : end + 1])
    except json.JSONDecodeError as e:
        raise BadReply(e.msg) from e
    if not isinstance(raw, dict):
        raise BadReply("expected an object")
    return coerce(raw, fields)


def coerce(raw: dict[str, Any], fields: list[FieldDef]) -> dict[str, Any]:
    """Keep known fields only, in their declared types. Servers without schema support drift."""
    out = {}
    for f in fields:
        v = raw.get(f.name)
        if f.type == "list":
            rows = v if isinstance(v, list) else []
            items = [coerce(r, f.columns) for r in rows if isinstance(r, dict)]
            out[f.name] = [r for r in items if any(x is not None for x in r.values())]
        elif v is None or (isinstance(v, str) and v.strip().lower() in ("", "null", "n/a")):
            out[f.name] = None
        elif f.type == "number":
            number = (
                v
                if isinstance(v, int | float) and not isinstance(v, bool)
                else parse_number(v, measure=is_measure(f))
            )
            out[f.name] = int(number) if number is not None and number == int(number) else number
        elif f.type == "boolean":
            out[f.name] = (
                v if isinstance(v, bool) else str(v).strip().lower() in ("true", "yes", "1")
            )
        elif f.type == "date" and not is_iso_date(v) and len(found := parse_dates(str(v))) == 1:
            out[f.name] = found.pop()  # only when the printed date has a single reading
        else:
            out[f.name] = str(v).strip()
    return out
