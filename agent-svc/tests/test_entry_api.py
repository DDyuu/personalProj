import base64
import json
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.api import entry as entry_api
from app.config import settings
from app.entry.erp_client import ErpInternalClient
from app.entry.lookup import MaterialCandidate, PoLineRef, PoRef, WarehouseRef
from app.entry.ocr import UnsupportedDocument
from app.entry.schema import ExtractionError
from app.entry.service import DraftError, EntryService, ExtractCommand
from app.llm.client import FakeLLM
from app.main import app

TOKEN = settings.erp_internal_token
TODAY = date(2026, 11, 11)

PO = PoRef(
    po_id=7,
    po_no="PO-2026-0001",
    supplier_name="华东紧固件",
    lines=(
        PoLineRef(11, 5, "M-001", "六角螺栓 M8", Decimal("100"), Decimal("40"), Decimal("1.20")),
    ),
)
WAREHOUSES = [WarehouseRef(1, "WH-A", "主仓")]

VALID_JSON = json.dumps(
    {
        "po_no": "PO-2026-0001",
        "receipt_date": "2026-11-11",
        "warehouse_code": "WH-A",
        "lines": [{"material_name": "六角螺栓 M8", "qty": 10, "unit_price": 1.2, "batch_no": "B-1"}],
    },
    ensure_ascii=False,
)
DOCUMENT = "采购单号：PO-2026-0001\n六角螺栓 M8  10  1.20"
CONTENT_B64 = base64.b64encode(DOCUMENT.encode("utf-8")).decode("ascii")


class FakeLookup:
    def __init__(self, po: PoRef | None = PO) -> None:
        self._po = po
        self.seen_dept_ids: list[int] | None = None

    def find_po(self, po_no: str, dept_ids: list[int] | None) -> PoRef | None:
        self.seen_dept_ids = dept_ids
        if self._po is not None and po_no == self._po.po_no:
            return self._po
        return None

    def warehouses(self) -> list[WarehouseRef]:
        return list(WAREHOUSES)

    def match_material(self, po_id: int, keyword: str, limit: int = 5) -> list[MaterialCandidate]:
        return [MaterialCandidate(PO.lines[0], 0.9)]


class FakeErp:
    def __init__(self, action_id: int = 88) -> None:
        self._action_id = action_id
        self.created: list[tuple[str, dict]] = []

    def create_action(self, run_id: str, payload: dict) -> int:
        self.created.append((run_id, payload))
        return self._action_id


class FakeAudit:
    def __init__(self) -> None:
        self.runs: list[dict] = []
        self.calls: list[dict] = []

    def start_run(self, run_id: str, user_id: int, mode: str = "interactive") -> None:
        self.runs.append({"runId": run_id, "userId": user_id, "mode": mode})

    def tool_call(self, run_id: str, user_id: int, seq: int, tool_name: str,
                  args: dict, duration_ms: int, ok: bool, mode: str = "interactive") -> None:
        self.calls.append({"runId": run_id, "userId": user_id, "seq": seq,
                           "toolName": tool_name, "args": args, "ok": ok, "mode": mode})


def command(user_id: int = 9, data_scope: str = "3",
            dept_ids: list[int] | None = None) -> ExtractCommand:
    return ExtractCommand(
        user_id=user_id,
        file_name="po.txt",
        content_type="text/plain",
        content_b64=CONTENT_B64,
        data_scope=data_scope,
        dept_ids=dept_ids,
    )


def build_service(llm_replies: list[str] | None = None, lookup: FakeLookup | None = None,
                  erp: FakeErp | None = None, audit: FakeAudit | None = None) -> tuple:
    lookup = lookup if lookup is not None else FakeLookup()
    erp = erp if erp is not None else FakeErp()
    audit = audit if audit is not None else FakeAudit()
    service = EntryService(lookup, FakeLLM(llm_replies or [VALID_JSON]), audit, erp, today=TODAY)
    return service, lookup, erp, audit


class StubService:
    def __init__(self, result: dict | None = None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error
        self.commands: list[ExtractCommand] = []

    def extract(self, command: ExtractCommand) -> dict:
        self.commands.append(command)
        if self._error is not None:
            raise self._error
        return self._result or {}


def api_client(monkeypatch, service) -> TestClient:
    monkeypatch.setattr(entry_api, "build_entry_service", lambda: service)
    return TestClient(app)


def post(client: TestClient, body: dict, token: str | None = TOKEN):
    headers = {} if token is None else {"X-ERP-Internal-Token": token}
    return client.post("/entry/extract", json=body, headers=headers)


BODY = {"user_id": 9, "file_name": "po.txt", "content_b64": CONTENT_B64}


def test_service_creates_action_with_draft_payload() -> None:
    service, _, erp, audit = build_service()

    result = service.extract(command())

    assert result["actionId"] == 88
    assert result["extractMode"] == "text"
    assert result["draft"]["poNo"] == "PO-2026-0001"
    assert result["draft"]["lines"][0]["materialCode"] == "M-001"

    run_id, payload = erp.created[0]
    assert run_id == result["runId"]
    assert set(payload) == {"draft"}
    assert payload["draft"]["poNo"] == "PO-2026-0001"
    assert payload["draft"]["lines"][0]["lineNo"] == 1

    assert [run["runId"] for run in audit.runs] == [result["runId"]]
    assert [call["seq"] for call in audit.calls] == [1, 2]
    assert [call["toolName"] for call in audit.calls] == ["extract_document", "create_receipt_draft"]
    assert all(call["ok"] for call in audit.calls)


def test_service_scope_all_skips_dept_filter() -> None:
    service, lookup, _, _ = build_service()

    service.extract(command(data_scope="all", dept_ids=[3]))

    assert lookup.seen_dept_ids is None


def test_service_raises_draft_error_when_po_missing() -> None:
    service, _, erp, audit = build_service(lookup=FakeLookup(po=None))

    with pytest.raises(DraftError):
        service.extract(command())

    assert erp.created == []
    assert len(audit.calls) == 1 and audit.calls[0]["ok"] is True


def test_service_marks_failed_extract() -> None:
    service, _, erp, audit = build_service(llm_replies=["not json"])

    with pytest.raises(ExtractionError):
        service.extract(command())

    assert len(audit.calls) == 1
    assert audit.calls[0]["seq"] == 1 and audit.calls[0]["ok"] is False
    assert erp.created == []


def test_erp_client_posts_internal_action(monkeypatch) -> None:
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"id": 31}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, json=json, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr("app.entry.erp_client.httpx.post", fake_post)
    client = ErpInternalClient("http://erp.local/", "tkn")

    assert client.create_action("run-1", {"draft": {"poNo": "P"}}) == 31
    assert captured["url"] == "http://erp.local/internal/agent/actions"
    assert captured["headers"] == {"X-ERP-Internal-Token": "tkn"}
    assert captured["json"] == {
        "runId": "run-1",
        "actionType": "create_receipt_draft",
        "payload": {"draft": {"poNo": "P"}},
    }


def test_extract_rejects_missing_token(monkeypatch) -> None:
    client = api_client(monkeypatch, StubService(error=AssertionError("不应调用服务")))

    response = post(client, BODY, token=None)

    assert response.status_code == 403


def test_extract_rejects_invalid_user_id(monkeypatch) -> None:
    client = api_client(monkeypatch, StubService(error=AssertionError("不应调用服务")))

    response = post(client, {**BODY, "user_id": 0})

    assert response.status_code == 400


def test_extract_returns_draft(monkeypatch) -> None:
    service = StubService(result={
        "actionId": 88,
        "runId": "run-1",
        "extractMode": "text",
        "draft": {"poNo": "PO-2026-0001", "lines": [{"lineNo": 1}], "blockers": 0},
    })
    client = api_client(monkeypatch, service)

    response = post(client, BODY)

    assert response.status_code == 200
    body = response.json()
    assert body["actionId"] == 88
    assert body["extractMode"] == "text"
    assert body["draft"]["lines"][0]["lineNo"] == 1
    assert service.commands[0].user_id == 9


def test_extract_unsupported_document_returns_422(monkeypatch) -> None:
    client = api_client(monkeypatch, StubService(
        error=UnsupportedDocument("图片 OCR 未启用（缺少 paddleocr/Pillow），请粘贴文本")))

    response = post(client, BODY)

    assert response.status_code == 422
    assert "请粘贴文本" in response.json()["detail"]


def test_extract_draft_error_returns_422(monkeypatch) -> None:
    client = api_client(monkeypatch, StubService(
        error=DraftError("采购订单 PO-2026-9999 不存在、未审批或不在数据权限内")))

    response = post(client, BODY)

    assert response.status_code == 422
    assert "PO-2026-9999" in response.json()["detail"]
