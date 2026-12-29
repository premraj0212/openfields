"""Compare extracted values with the ones a person approved."""

from __future__ import annotations

from typing import Any

from openfields.projects.fields import FieldDef


def same(want: Any, got: Any) -> bool:
    if want in (None, "") or got in (None, ""):
        return want in (None, "") and got in (None, "")
    if isinstance(want, bool) or isinstance(got, bool):
        return want is got
    if isinstance(want, int | float):
        return isinstance(got, int | float) and abs(want - got) < 0.005
    if isinstance(want, list):
        return (
            isinstance(got, list)
            and len(want) == len(got)
            and all(same(w.get(k), g.get(k)) for w, g in zip(want, got, strict=True) for k in w)
        )
    return _plain(want) == _plain(got)


def _plain(v: Any) -> str:
    return " ".join(str(v).casefold().split()).strip(". ")


def summarise(fields: list[FieldDef], pairs: list[tuple[dict, dict]]) -> dict[str, Any]:
    """Counts, not percentages: with a handful of documents a percentage misleads."""
    table = {
        f.name: {
            "right": sum(same(w.get(f.name), g.get(f.name)) for w, g in pairs),
            "of": len(pairs),
        }
        for f in fields
    }
    return {
        "fields": table,
        "right": sum(c["right"] for c in table.values()),
        "of": sum(c["of"] for c in table.values()),
    }
