import json
from decimal import Decimal

import pytest

from app.entry.schema import ExtractionError, parse_extraction

VALID = {
    "po_no": "PO-2026-0001",
    "receipt_date": "2026-11-11",
    "warehouse_code": None,
    "lines": [
        {
            "material_name": "六角螺栓 M8",
            "material_code": "M-001",
            "qty": "1,200",
            "unit_price": 1.2,
            "batch_no": "B20261111",
        },
        {
            "material_name": "不锈钢垫片",
            "qty": 100,
            "unit_price": 0.35,
            "batch_no": "-",
        },
    ],
}


def test_parse_valid_json_returns_document() -> None:
    doc = parse_extraction(json.dumps(VALID, ensure_ascii=False))

    assert doc.po_no == "PO-2026-0001"
    assert doc.receipt_date == "2026-11-11"
    assert doc.warehouse_code is None
    assert len(doc.lines) == 2
    assert doc.lines[0].qty == Decimal("1200")
    assert doc.lines[0].unit_price == Decimal("1.2")
    assert doc.lines[0].material_code == "M-001"
    assert doc.lines[1].batch_no is None


def test_parse_accepts_markdown_fence() -> None:
    raw = f"```json\n{json.dumps(VALID, ensure_ascii=False)}\n```"

    doc = parse_extraction(raw)

    assert doc.po_no == "PO-2026-0001"


def test_missing_po_no_raises() -> None:
    payload = dict(VALID, po_no="")

    with pytest.raises(ExtractionError, match="po_no"):
        parse_extraction(json.dumps(payload))


def test_empty_lines_raises() -> None:
    payload = dict(VALID, lines=[])

    with pytest.raises(ExtractionError, match="lines"):
        parse_extraction(json.dumps(payload))


@pytest.mark.parametrize("qty", [0, -1, "abc"])
def test_invalid_qty_raises(qty) -> None:
    payload = {
        "po_no": "PO-1",
        "lines": [{"material_name": "螺栓", "qty": qty}],
    }

    with pytest.raises(ExtractionError):
        parse_extraction(json.dumps(payload))


def test_blank_batch_no_becomes_none() -> None:
    payload = {
        "po_no": "PO-1",
        "lines": [{"material_name": "螺栓", "qty": 10, "batch_no": "-"}],
    }

    doc = parse_extraction(json.dumps(payload))

    assert doc.lines[0].batch_no is None


def test_invalid_json_raises() -> None:
    with pytest.raises(ExtractionError, match="JSON"):
        parse_extraction("not json")
