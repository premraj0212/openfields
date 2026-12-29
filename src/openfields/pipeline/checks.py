"""Reasons a person should look at a value. Always words, never a made-up percentage."""

from __future__ import annotations

from typing import Any

from openfields.pipeline.read import Line
from openfields.pipeline.trace import is_iso_date

LOW_OCR_CONFIDENCE = 0.8


def check_field(
    value: Any, kind: str, required: bool, found: list[int], lines: list[Line]
) -> list[str]:
    if value is None or value == "" or value == []:
        return ["Required but missing"] if required else []
    if kind in ("boolean", "list"):
        return []
    reasons = []
    if kind == "date" and not is_iso_date(value):
        reasons.append("Not a valid date")
    if not found:
        reasons.append("Not found on the page")
    elif min(lines[i].confidence for i in found) < LOW_OCR_CONFIDENCE:
        reasons.append("Text was hard to read")
    return reasons


def check_rules(data: dict[str, Any]) -> dict[str, str]:
    """Arithmetic that should hold when a project has these common fields."""
    problems = {}
    subtotal, tax, total = (data.get(k) for k in ("subtotal", "tax", "total"))
    if all(isinstance(v, int | float) for v in (subtotal, tax, total)):
        if abs(subtotal + tax - total) > max(0.02, abs(total) * 0.0005):
            problems["total"] = "Subtotal plus tax does not equal the total"
    items = data.get("line_items")
    amounts = [i.get("amount") for i in items if isinstance(i, dict)] if items else []
    if amounts and all(isinstance(a, int | float) for a in amounts):
        targets = [v for v in (subtotal, total) if isinstance(v, int | float)]
        if targets and all(abs(sum(amounts) - t) > max(0.02, abs(t) * 0.0005) for t in targets):
            problems.setdefault("total", "Line items do not add up to the subtotal or total")
    issued, due = data.get("invoice_date"), data.get("due_date")
    if is_iso_date(issued) and is_iso_date(due) and due < issued:
        problems["due_date"] = "Due date is before the invoice date"
    return problems
