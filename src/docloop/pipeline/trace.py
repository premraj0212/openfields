"""Find where on the page a value came from. Plain code, so the model cannot invent a source."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from dateutil import parser as dates
from rapidfuzz import fuzz

from docloop.pipeline.read import Line

_NUMBER = re.compile(r"\(?-?\s?\d[\d.,' ]*\)?")
_DATE = re.compile(
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/. ]\d{1,2}[-/. ]\d{2,4}"
    r"|\d{1,2}(?:st|nd|rd|th)?[ -]*[A-Za-z]{3,9}\.?,?[ -]*\d{2,4}"
    r"|[A-Za-z]{3,9}\.? *\d{1,2}(?:st|nd|rd|th)?,? *\d{2,4}"
)


def parse_number(raw: str) -> float | None:
    """Read a printed number. A lone separator before exactly three digits means thousands."""
    found = _NUMBER.search(str(raw))
    if not found:
        return None
    token = found.group()
    negative = "-" in token or (token.startswith("(") and token.endswith(")"))
    s = re.sub(r"[^\d.,]", "", token).strip(".,")
    if not s:
        return None
    last = max(s.rfind("."), s.rfind(","))
    if last >= 0:
        whole, tail = re.sub(r"[.,]", "", s[:last]), s[last + 1 :]
        both = "." in s and "," in s
        repeated = s.count(s[last]) > 1
        thousands = len(tail) == 3 and not both and whole.lstrip("0") != ""
        s = whole + tail if thousands or repeated else f"{whole or 0}.{tail}"
    return -float(s) if negative else float(s)


def parse_dates(raw: str) -> set[str]:
    """Every ISO date the text could mean: 03/04/2026 has two readings."""
    found = set()
    for token in _DATE.findall(raw):
        for day_first in (False, True):
            try:
                year_first = bool(re.match(r"\d{4}", token))
                found.add(
                    dates.parse(token, dayfirst=day_first and not year_first, yearfirst=year_first)
                    .date()
                    .isoformat()
                )
            except (ValueError, OverflowError):
                pass
    return found


def is_iso_date(value: Any) -> bool:
    try:
        return isinstance(value, str) and bool(date.fromisoformat(value))
    except ValueError:
        return False


def _plain(s: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", s.casefold()).split())


def trace(value: Any, kind: str, lines: list[Line]) -> list[int]:
    """Indexes of the lines that contain the value, or an empty list."""
    if value is None or value == "" or kind in ("boolean", "list"):
        return []
    if kind == "number":
        hits = [
            i
            for i, line in enumerate(lines)
            if any(_same(parse_number(t), value) for t in _NUMBER.findall(line.text))
        ]
        return hits[-1:]  # amounts repeat; the last is usually the total being asked about
    if kind == "date":
        return [i for i, line in enumerate(lines) if value in parse_dates(line.text)][:1]
    want = _plain(str(value))
    if not want:
        return []
    texts = [_plain(line.text) for line in lines]
    for i, text in enumerate(texts):
        if re.search(rf"\b{re.escape(want)}\b", text):
            return [i]
    for size in (2, 3, 4):
        for i in range(len(texts) - size + 1):
            if want in " ".join(texts[i : i + size]):
                return list(range(i, i + size))
    if len(want) >= 5:
        best = max(range(len(texts)), key=lambda i: fuzz.ratio(want, texts[i]), default=None)
        if best is not None and fuzz.ratio(want, texts[best]) >= 88:
            return [best]
    return []


def printed_amount(value: float, lines: list[Line]) -> float:
    """Fix 60.000 read as 60: when only the thousands reading is on the page, use that."""
    tokens = [t for line in lines for t in _NUMBER.findall(line.text)]
    if value in {parse_number(t) for t in tokens}:
        return value
    for t in tokens:
        printed = parse_number(t)
        digits = re.sub(r"[^\d.,]", "", t).strip(".,")
        if printed is not None and re.fullmatch(r"\d{1,3}[.,]\d{3}", digits):
            if abs(float(digits.replace(",", ".")) - abs(value)) < 1e-9:
                return printed
    return value


def _same(found: float | None, value: Any) -> bool:
    return found is not None and isinstance(value, int | float) and abs(found - value) < 0.005
