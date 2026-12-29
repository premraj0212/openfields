"""Find where on the page a value came from. Plain code, so the model cannot invent a source."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from dateutil import parser as dates
from rapidfuzz import fuzz

from openfields.pipeline.read import Line

NUMBER = re.compile(r"\(?-?\s?\d[\d.,' ]*\)?")
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = re.compile(
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/. ]\d{1,2}[-/. ]\d{2,4}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[ -]*{_MONTH},?[ -]*\d{{2,4}}"
    rf"|\b{_MONTH} *\d{{1,2}}(?:st|nd|rd|th)?,? *\d{{2,4}}",
    re.IGNORECASE,
)


def parse_number(raw: str, measure: bool = False) -> float | None:
    """Read a printed number. A lone separator before exactly three digits means thousands,
    except in a measure such as a weight, where a dot is a decimal point."""
    found = NUMBER.search(str(raw))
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
        if measure and s[last] == "." and not repeated:
            thousands = False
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


def trace(
    value: Any, kind: str, lines: list[Line], name: str = "", exact: bool = False
) -> list[int]:
    """Indexes of the lines that contain the value, or an empty list.

    `name` is the field's name, used to pick between repeats. `exact` rules out near matches.
    """
    if value is None or value == "" or kind in ("boolean", "list"):
        return []
    if kind == "number":
        hits = [
            i
            for i, line in enumerate(lines)
            if any(_same(parse_number(t), value) for t in NUMBER.findall(line.text))
        ]
        return [i for i in hits if _labelled(i, name, lines)][-1:] or hits[-1:]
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
            if re.search(rf"\b{re.escape(want)}\b", " ".join(texts[i : i + size])):
                return list(range(i, i + size))
    if len(want) >= 5 and not exact:
        best = max(range(len(texts)), key=lambda i: fuzz.ratio(want, texts[i]), default=None)
        if best is not None and fuzz.ratio(want, texts[best]) >= 88:
            return [best]
    return []


def _labelled(i: int, name: str, lines: list[Line]) -> bool:
    """Whether the field's name is printed on the same row as this line."""
    here = lines[i]
    height = here.box[3] - here.box[1]
    row = [x for x in lines if x.page == here.page and abs(x.middle - here.middle) < 0.5 * height]
    return (
        bool(name)
        and _plain(name.replace("_", " ")) in _plain(" ".join(x.text for x in row)).split()
    )


def _same(found: float | None, value: Any) -> bool:
    return found is not None and isinstance(value, int | float) and abs(found - value) < 0.005
