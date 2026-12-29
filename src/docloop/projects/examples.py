"""Corrected documents reused as worked examples in the prompt."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from docloop.pipeline.extract import Extraction, FieldResult, is_measure
from docloop.pipeline.read import Document, Line
from docloop.pipeline.trace import NUMBER, parse_number, trace
from docloop.projects.fields import FieldDef

Example = tuple[str, str, dict[str, Any]]  # id, document text, answer as printed

MAX_EXAMPLES = 2
MAX_CHARACTERS = 9000


def as_printed(data: dict[str, Any], fields: list[FieldDef], lines: list[Line]) -> dict[str, Any]:
    """The answer the model should have written: amounts look the way they do on the page."""
    tokens = [t.strip(" '") for line in lines for t in NUMBER.findall(line.text)]

    def one(f: FieldDef, value: Any) -> Any:
        if f.type == "list":
            return [{c.name: one(c, row.get(c.name)) for c in f.columns} for row in value or []]
        if f.type != "number" or value is None:
            return value
        measure = is_measure(f)
        for t in reversed(tokens):
            if parse_number(t, measure) == value:
                return t
        plain = f"{value:.10f}".rstrip("0").rstrip(".")
        # "1234.567" would be read as thousands, so spell out a fourth decimal.
        return plain if parse_number(plain, measure) == value else plain + "0"

    return {f.name: one(f, data.get(f.name)) for f in fields}


WITHHELD = "Withheld: not found in this document"


def withhold_untraced(result: Extraction, fields: list[FieldDef], document: Document) -> None:
    """Blank every value that is not in the caller's own document.

    API callers may not see the documents used as examples, and a crafted file could ask the model
    to repeat them. Very short text, such as a currency code, is allowed.
    """

    def clean(f: FieldDef, value: Any) -> tuple[Any, bool]:
        if f.type == "list":
            rows = [{c.name: clean(c, row.get(c.name)) for c in f.columns} for row in value or []]
            found = any(hidden for row in rows for _, hidden in row.values())
            return [{k: v for k, (v, _) in row.items()} for row in rows], found
        harmless = value is None or f.type == "boolean" or (f.type == "text" and len(value) <= 3)
        hidden = not harmless and not trace(value, f.type, document.lines)
        return (None if hidden else value), hidden

    for f in fields:
        value, hidden = clean(f, result.data[f.name])
        if hidden:
            result.data[f.name] = value
            result.fields[f.name] = FieldResult(value=value, reasons=[WITHHELD])


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]{2,}", text.casefold())


def choose(
    text: str, pool: list[Example], limit: int = MAX_EXAMPLES, budget: int = MAX_CHARACTERS
) -> list[Example]:
    """The most similar documents (BM25), best first, that fit in the budget."""
    if not pool:
        return []
    bags = [Counter(_words(t)) for _, t, _ in pool]
    average = sum(sum(b.values()) for b in bags) / len(bags) or 1
    seen_in = Counter(w for b in bags for w in b)

    def score(bag: Counter) -> float:
        length, total = sum(bag.values()), 0.0
        for w in set(_words(text)):
            if w in bag:
                rarity = math.log(1 + (len(bags) - seen_in[w] + 0.5) / (seen_in[w] + 0.5))
                total += rarity * bag[w] * 2.5 / (bag[w] + 1.5 * (0.25 + 0.75 * length / average))
        return total

    chosen, used = [], 0
    for i in sorted(range(len(pool)), key=lambda i: -score(bags[i])):
        size = len(pool[i][1]) + len(str(pool[i][2]))
        if len(chosen) < limit and used + size <= budget:
            chosen.append(pool[i])
            used += size
    return chosen
