import json

import pytest

from app.entry.schema import ExtractionError, parse_extraction_partial


def test_complete_payload_has_no_errors():
    raw = json.dumps({
        "po_no": "PO-1",
        "receipt_date": "2026-11-11",
        "warehouse_code": "WH-A",
        "lines": [{"material_name": "六角螺栓", "qty": 10}],
    }, ensure_ascii=False)

    partial = parse_extraction_partial(raw)

    assert partial.po_no == "PO-1"
    assert partial.errors == []
    assert partial.lines[0].qty == 10


def test_missing_po_and_lines_are_recorded_not_raised():
    partial = parse_extraction_partial('{"receipt_date":"2026-11-11"}')

    assert partial.po_no == ""
    assert "po_no_missing" in partial.errors
    assert "lines_empty" in partial.errors


def test_line_missing_name_or_qty_is_kept_with_error():
    partial = parse_extraction_partial(json.dumps({
        "po_no": "PO-1",
        "lines": [{"material_name": "", "qty": 10},
                  {"material_name": "垫片", "qty": ""}],
    }, ensure_ascii=False))

    assert "line_1_name_missing" in partial.errors
    assert partial.lines[0].qty == 10
    assert "line_2_qty_missing" in partial.errors
    assert partial.lines[1].material_name == "垫片"


def test_invalid_json_raises():
    with pytest.raises(ExtractionError):
        parse_extraction_partial("not-json")
