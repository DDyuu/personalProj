import pytest

from app.mcp import resources, tools
from app.mcp.principal import Principal, reset_current, set_current


class _FakeEntryService:
    def __init__(self) -> None:
        self.commands: list = []

    def extract(self, command) -> dict:
        self.commands.append(command)
        return {
            "actionId": 42,
            "runId": "run-1",
            "extractMode": "text",
            "draft": {"poNo": "PO-2026-0001", "lines": []},
        }


@pytest.fixture
def buyer():
    principal = Principal(user_id=2, user_name="buyer", dept_ids=[1, 2], data_scope="dept")
    token = set_current(principal)
    yield principal
    reset_current(token)


def test_extract_tool_registered_as_draft() -> None:
    assert tools.TOOL_RISK["extract_receipt_document"] == "DRAFT"


def test_contract_lists_draft_resource() -> None:
    payload = resources.contract_tools()

    assert "erp://draft/receipt/{action_id}" in payload["resource_uris"]
    assert payload["tools"]["extract_receipt_document"]["risk"] == "DRAFT"


def test_receipt_draft_degrades_on_http_error(monkeypatch) -> None:
    class _Resp:
        status_code = 404

    monkeypatch.setattr(resources.httpx, "get", lambda *a, **k: _Resp())

    payload = resources.receipt_draft("99")

    assert payload["action_id"] == "99"
    assert payload["available"] is False
    assert "404" in payload["reason"]


def test_receipt_draft_reads_java_internal_api(monkeypatch) -> None:
    seen = {}

    class _Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": 42, "status": "pending", "result": {"grnId": 7, "grnNo": "GRN-1"}}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        seen["token"] = (headers or {}).get("X-ERP-Internal-Token")
        return _Resp()

    monkeypatch.setattr(resources.httpx, "get", fake_get)

    payload = resources.receipt_draft("42")

    assert payload["available"] is True
    assert payload["result"]["grnNo"] == "GRN-1"
    assert seen["url"].endswith("/internal/agent/actions/42")
    assert seen["token"] == resources.settings.erp_internal_token


def test_extract_forwards_principal_and_mode(monkeypatch, buyer) -> None:
    fake = _FakeEntryService()
    monkeypatch.setattr(tools, "_entry_service", lambda: fake)

    result = tools.extract_receipt_document(
        "receipt.txt", "text/plain", "UE8tMjAyNi0wMDAx")

    command = fake.commands[0]
    assert command.user_id == 2
    assert command.data_scope == "dept"
    assert command.dept_ids == [1, 2]
    assert command.mode == "mcp"
    assert command.content_type == "text/plain"
    assert result["action_id"] == 42
    assert result["status"] == "pending"
    assert result["extract_mode"] == "text"
    assert result["message"] == tools.DRAFT_MESSAGE


def test_extract_rejects_empty_inputs(monkeypatch, buyer) -> None:
    fake = _FakeEntryService()
    monkeypatch.setattr(tools, "_entry_service", lambda: fake)

    with pytest.raises(ValueError, match="file_name"):
        tools.extract_receipt_document("  ", "text/plain", "UE8=")
    with pytest.raises(ValueError, match="content_b64"):
        tools.extract_receipt_document("receipt.txt", "text/plain", "")

    assert fake.commands == []
