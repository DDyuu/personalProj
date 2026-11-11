import json

import pytest

from app.entry.extract import extract_document
from app.entry.schema import ExtractionError
from app.llm.client import FakeLLM

VALID_JSON = json.dumps(
    {
        "po_no": "PO-2026-0001",
        "receipt_date": "2026-11-11",
        "warehouse_code": None,
        "lines": [{"material_name": "六角螺栓 M8", "qty": 40, "unit_price": 1.2, "batch_no": None}],
    },
    ensure_ascii=False,
)

DOCUMENT = "采购单号：PO-2026-0001\n六角螺栓 M8  40  1.20"


def test_retry_once_then_success() -> None:
    llm = FakeLLM(["not json", VALID_JSON])

    doc = extract_document(DOCUMENT, llm)

    assert doc.po_no == "PO-2026-0001"
    assert len(llm.calls) == 2
    assert "上一次输出无法解析" in llm.calls[1]


def test_two_invalid_outputs_raise_after_two_calls() -> None:
    llm = FakeLLM(["not json", "still not json"])

    with pytest.raises(ExtractionError):
        extract_document(DOCUMENT, llm)

    assert len(llm.calls) == 2


def test_blank_document_does_not_call_llm() -> None:
    llm = FakeLLM([VALID_JSON])

    with pytest.raises(ExtractionError, match="文档正文为空"):
        extract_document("   ", llm)

    assert llm.calls == []
