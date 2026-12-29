import pytest

from docloop.pipeline.checks import check_field, check_rules
from docloop.pipeline.trace import parse_number, trace
from tests.test_fields_prompt import line


@pytest.mark.parametrize(
    "raw,want",
    [
        ("5,300.00", 5300),
        ("1.234,56", 1234.56),
        ("45.500", 45500),
        ("45,500", 45500),
        ("Rp 1.591.600", 1591600),
        ("$12.5", 12.5),
        ("(20.00)", -20),
        ("-3", -3),
        ("0.125", 0.125),
        ("abc", None),
    ],
)
def test_parse_number(raw, want):
    assert parse_number(raw) == want


LINES = [
    line("ACME Trading Ltd.", 0.1, 0.1),
    line("Date: 18 May 2026", 0.1, 0.2),
    line("Total $5,300.00", 0.1, 0.3),
    line("12 Long Street", 0.1, 0.4),
    line("Halifax", 0.1, 0.42),
]


@pytest.mark.parametrize(
    "value,kind,want",
    [
        ("Acme Trading Ltd", "text", [0]),
        ("2026-05-18", "date", [1]),
        (5300, "number", [2]),
        ("12 Long Street Halifax", "text", [3, 4]),
        ("Globex", "text", []),
        (999, "number", []),
        (None, "text", []),
    ],
)
def test_trace(value, kind, want):
    assert trace(value, kind, LINES) == want


def test_flags_explain_themselves():
    assert check_field(5300, "number", True, [2], LINES) == []
    assert check_field("Globex", "text", False, [], LINES) == ["Not found on the page"]
    assert check_field(None, "text", True, [], LINES) == ["Required but missing"]
    assert check_field(None, "text", False, [], LINES) == []
    blurry = [line("Total 8", 0.1, 0.1, conf=0.5)]
    assert check_field(8, "number", False, [0], blurry) == ["Text was hard to read"]


def test_total_rule():
    assert check_rules({"subtotal": 100, "tax": 15, "total": 115}) == {}
    assert "total" in check_rules({"subtotal": 100, "tax": 15, "total": 151})
    assert check_rules({"subtotal": 100, "tax": None, "total": 151}) == {}
