import pytest

from openfields.pipeline.checks import check_field, check_rules
from openfields.pipeline.trace import parse_dates, parse_number, trace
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


def test_items_must_add_up_to_something():
    items = [{"amount": 10}, {"amount": 5}]
    assert check_rules({"line_items": items, "subtotal": 15, "total": 17}) == {}
    assert check_rules({"line_items": items, "subtotal": None, "total": 15}) == {}
    assert "total" in check_rules({"line_items": items, "subtotal": None, "total": 50})
    assert check_rules({"line_items": [{"amount": None}], "total": 50}) == {}


def test_repeated_amount_is_traced_to_its_own_label():
    page = [
        line("Subtotal", 0.1, 0.1),
        line("9.00", 0.8, 0.1),
        line("Total", 0.1, 0.2),
        line("9.00", 0.8, 0.2),
        line("Cash", 0.1, 0.3),
        line("9.00", 0.8, 0.3),
    ]
    assert trace(9, "number", page, name="total") == [3]
    assert trace(9, "number", page, name="subtotal") == [1]
    assert trace(9, "number", page) == [5]


def test_exact_tracing_accepts_no_near_misses():
    page = [line("Account 12345678", 0.1, 0.1)]
    assert trace("Account 12345679", "text", page) == [0]
    assert trace("Account 12345679", "text", page, exact=True) == []
    assert trace("ccount 1234", "text", page, exact=True) == []


@pytest.mark.parametrize(
    "text,want",
    [
        ("Due 2026-05-01", {"2026-05-01"}),
        ("Date 03/04/2026", {"2026-03-04", "2026-04-03"}),
        ("Apr 08, 2026", {"2026-04-08"}),
        ("1st September 2026", {"2026-09-01"}),
        ("17.09.2026", {"2026-09-17"}),
        ("Order 12 of 2026", set()),
    ],
)
def test_parse_dates(text, want):
    assert parse_dates(text) == want
