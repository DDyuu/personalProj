import base64
import json
from datetime import date
from decimal import Decimal

import pytest

from app.entry.chat import ChatSessionError, EntryChatService
from app.entry.lookup import MaterialCandidate, PoLineRef, PoRef, WarehouseRef
from app.entry.service import ExtractCommand
from app.llm.client import FakeLLM

TODAY = date(2026, 11, 11)
PO = PoRef(
    po_id=7,
    po_no="PO-2026-0001",
    supplier_name="华东紧固件",
    lines=(
        PoLineRef(11, 5, "M-001", "六角螺栓 M8", Decimal("100"), Decimal("40"), Decimal("1.20")),
        PoLineRef(12, 6, "M-002", "不锈钢垫片", Decimal("50"), Decimal("0"), Decimal("2.00")),
    ),
)
WAREHOUSES = [WarehouseRef(1, "WH-A", "主仓"), WarehouseRef(2, "WH-B", "备件仓")]


class FakeLookup:
    def __init__(self) -> None:
        self.seen_dept_ids: list[int] | None = None

    def find_po(self, po_no: str, dept_ids: list[int] | None):
        self.seen_dept_ids = dept_ids
        return PO if po_no == PO.po_no else None

    def warehouses(self):
        return list(WAREHOUSES)

    def match_material(self, po_id: int, keyword: str, limit: int = 5):
        if keyword == "螺栓":
            return [MaterialCandidate(PO.lines[0], 0.90),
                    MaterialCandidate(PO.lines[1], 0.88)]
        if "六角" in keyword:
            return [MaterialCandidate(PO.lines[0], 0.95)]
        if "垫片" in keyword:
            return [MaterialCandidate(PO.lines[1], 0.95)]
        return []


class FakeErp:
    def __init__(self) -> None:
        self.created: list[tuple[str, dict]] = []

    def create_action(self, run_id: str, payload: dict) -> int:
        self.created.append((run_id, payload))
        return 88

    def get_action(self, action_id: int) -> dict:
        return {"draft": {"poNo": PO.po_no, "lines": []}}


class FakeAudit:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.finishes: list[str] = []

    def start_run(self, run_id, user_id, mode="interactive") -> None:
        pass

    def finish_run(self, run_id, status="success") -> None:
        self.finishes.append(status)

    def tool_call(self, run_id, user_id, seq, tool_name, args,
                  duration_ms, ok, mode="interactive") -> None:
        self.calls.append({"tool": tool_name, "seq": seq, "ok": ok})


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _service(reply: dict, lookup=None, erp=None, audit=None):
    erp = erp or FakeErp()
    audit = audit or FakeAudit()
    service = EntryChatService(
        lookup or FakeLookup(),
        FakeLLM([json.dumps(reply, ensure_ascii=False)]),
        audit, erp, today=TODAY)
    return service, erp, audit


def _command(data_scope="3", dept_ids=None) -> ExtractCommand:
    return ExtractCommand(
        user_id=9, file_name="delivery.txt", content_type="text/plain",
        content_b64=_b64("送货单"), data_scope=data_scope, dept_ids=dept_ids)


def _doc(**overrides) -> dict:
    payload = {
        "po_no": PO.po_no,
        "receipt_date": "2026-11-11",
        "warehouse_code": "WH-A",
        "lines": [{"material_name": "六角螺栓 M8", "qty": 10}],
    }
    payload.update(overrides)
    return payload


def test_complete_document_creates_action_without_questions():
    service, erp, audit = _service(_doc())

    result = service.start(_command())

    assert result["stage"] == "created"
    assert result["questions"] == []
    assert result["actionId"] == 88
    assert result["draft"]["poNo"] == PO.po_no
    assert len(erp.created) == 1
    assert erp.created[0][1]["idempotencyKey"]
    assert [c["tool"] for c in audit.calls] == [
        "extract_document", "create_receipt_draft"]
    assert audit.finishes[-1] == "success"


def test_missing_po_asks_question_and_does_not_create():
    service, erp, _ = _service(_doc(po_no=""))

    result = service.start(_command())

    assert result["stage"] == "collect"
    assert [q["id"] for q in result["questions"]] == ["header.po_no"]
    assert result["draft"] is None
    assert erp.created == []


def test_answer_po_then_date_and_warehouse_then_create():
    service, erp, _ = _service(_doc(po_no="", receipt_date=None, warehouse_code=None))

    first = service.start(_command())
    assert [q["id"] for q in first["questions"]] == ["header.po_no"]

    second = service.answer(first["session"], {"header.po_no": PO.po_no}, _command())
    assert {q["id"] for q in second["questions"]} == {
        "header.receipt_date", "header.warehouse"}

    third = service.answer(second["session"], {
        "header.receipt_date": "2026-11-12",
        "header.warehouse": "WH-B",
    }, _command())

    assert third["stage"] == "created"
    assert third["draft"]["warehouseCode"] == "WH-B"
    assert len(erp.created) == 1


def test_ambiguous_material_requires_candidate_selection():
    service, erp, _ = _service(_doc(lines=[
        {"material_name": "螺栓", "qty": 10}]))

    first = service.start(_command())

    assert first["stage"] == "collect"
    assert first["questions"][0]["id"] == "line.1.candidate"
    assert len(first["questions"][0]["options"]) == 2

    second = service.answer(first["session"], {
        "line.1.candidate": "M-002"}, _command())

    assert second["stage"] == "created"
    assert second["draft"]["lines"][0]["materialCode"] == "M-002"
    assert len(erp.created) == 1


def test_candidate_must_belong_to_po():
    service, _, _ = _service(_doc(lines=[
        {"material_name": "螺栓", "qty": 10}]))
    first = service.start(_command())

    with pytest.raises(ChatSessionError):
        service.answer(first["session"], {
            "line.1.candidate": "NOT-IN-PO"}, _command())


def test_qty_over_asks_adjustment_then_creates():
    service, erp, _ = _service(_doc(lines=[
        {"material_name": "六角螺栓 M8", "qty": 100}]))

    first = service.start(_command())

    assert first["stage"] == "collect"
    qty_question = next(q for q in first["questions"] if q["id"] == "line.1.qty")
    assert qty_question["max"] == 60.0

    second = service.answer(first["session"], {"line.1.qty": 10}, _command())

    assert second["stage"] == "created"
    assert len(erp.created) == 1


def test_empty_lines_asks_manual_input_then_creates():
    service, erp, _ = _service(_doc(lines=[]))

    first = service.start(_command())
    assert [q["id"] for q in first["questions"]] == ["lines.new"]

    second = service.answer(first["session"], {
        "lines.new": "六角螺栓 M8,10"}, _command())

    assert second["stage"] == "created"
    assert len(erp.created) == 1


def test_unknown_question_id_is_rejected():
    service, _, _ = _service(_doc(po_no=""))

    first = service.start(_command())

    with pytest.raises(ChatSessionError):
        service.answer(first["session"], {"header.receipt_date": "2026-11-11"},
                       _command())


def test_full_scope_passes_none_dept_ids():
    lookup = FakeLookup()
    service, _, _ = _service(_doc(), lookup=lookup)

    service.start(_command(data_scope="all"))

    assert lookup.seen_dept_ids is None
