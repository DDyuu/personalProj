import json
from datetime import date

from app.llm.client import FakeLLM
from app.supplier_risk.service import SupplierRiskService

METRICS = {
    "supplierCode": "S-001",
    "supplierName": "华东紧固件",
    "poCount": 10,
    "receivedPoCount": 8,
    "onTimeCount": 5,
    "onTimeRate": 0.62,
    "totalAmount": 100000.0,
    "lateCount": 3,
    "maxOverdueDays": 20,
    "priceVarCount": 2,
    "maxPriceDev": 12.0,
    "invoiceVarCount": 1,
    "invoiceExceptionCount": 0,
    "deliverySamples": [{"poNo": "PO-1"}],
    "priceSamples": [{"grnNo": "GRN-1"}],
    "invoiceSamples": [{"invoiceNo": "INV-1"}],
}


class FakeRepo:
    def __init__(self) -> None:
        self.existing = None
        self.saved_queries = 0

    def list_suppliers(self, days=180, limit=50):
        return [METRICS]

    def supplier_metrics(self, code, days=180):
        return dict(METRICS) if code == "S-001" else None

    def report_by_event_id(self, event_id):
        self.saved_queries += 1
        return self.existing

    def list_reports(self, role="admin", limit=20):
        return []

    def supplier_by_invoice(self, invoice_no):
        return "S-001"

    def supplier_by_grn(self, grn_no):
        return "S-001"


class FakeKb:
    def call(self, run_id, tool, args):
        return {"policies": [{"doc_code": "POL-SUP-001", "section": "6.1",
                              "content": "及时率低于 80% 列为预警供应商"}]}


class FakeAudit:
    def __init__(self) -> None:
        self.starts = []
        self.finishes = []
        self.calls = []

    def start_run(self, run_id, user_id, mode="interactive"):
        self.starts.append({"run_id": run_id, "user_id": user_id, "mode": mode})

    def finish_run(self, run_id, status="success"):
        self.finishes.append(status)

    def tool_call(self, run_id, user_id, seq, tool_name, args,
                  duration_ms, ok, mode="interactive"):
        self.calls.append({"tool": tool_name, "seq": seq, "ok": ok, "mode": mode})


class FakeResponse:
    def __init__(self, inserted=True) -> None:
        self._inserted = inserted

    def raise_for_status(self):
        return None

    def json(self):
        return {"inserted": self._inserted}


def _service(replies=None, inserted=True, repo=None, audit=None):
    replies = replies or [
        json.dumps({"tool": "finish", "args": {}, "reason": "ok"}),
        json.dumps({
            "finding": "供应商及时率 62%，逾期最长 20 天，价差最高 12%",
            "evidence": [{"type": "query", "ref": "PO-1", "note": "逾期样本"},
                         {"type": "policy", "ref": "POL-SUP-001 6.1",
                          "note": "及时率低于 80% 预警"}],
            "hypotheses": [{"cause": "产能不足", "confidence": 0.6}],
            "suggested_action": "按 POL-SUP-001 6.1 下调分配比例",
            "visible_to_roles": ["buyer"],
        }),
    ]
    repo = repo or FakeRepo()
    audit = audit or FakeAudit()
    service = SupplierRiskService(repo, FakeLLM(replies), FakeKb(), audit,
                                  "http://127.0.0.1:8080", "token")
    return service, repo, audit


def test_review_generates_report_and_finishes_audit(monkeypatch):
    monkeypatch.setattr("app.supplier_risk.service.httpx.post",
                        lambda *a, **k: FakeResponse(True))
    service, _, audit = _service()

    result = service.review("S-001", 180, user_id=1)

    assert result["report"]["finding"].startswith("供应商及时率")
    assert result["report"]["visibleToRoles"] == [
        "buyer", "purchase_manager", "finance"]
    assert audit.starts[0]["mode"] == "interactive"
    assert audit.finishes[-1] == "success"
    assert any(call["tool"] == "search_policy" for call in audit.calls)


def test_review_reuses_existing_report(monkeypatch):
    def _fail(*args, **kwargs):
        raise AssertionError("不应重复调用 LLM/写入")

    monkeypatch.setattr("app.supplier_risk.service.httpx.post", _fail)
    repo = FakeRepo()
    repo.existing = {"id": 1, "finding": "已有报告"}
    service, _, audit = _service(repo=repo)

    result = service.review("S-001", 180, user_id=1)

    assert result["reused"] is True
    assert result["report"]["id"] == 1
    assert audit.starts == []


def test_bad_llm_report_falls_back(monkeypatch):
    monkeypatch.setattr("app.supplier_risk.service.httpx.post",
                        lambda *a, **k: FakeResponse(True))
    service, _, _ = _service(replies=[
        json.dumps({"tool": "finish"}),
        json.dumps({"finding": "没有制度引用"}),
    ])

    result = service.review("S-001", 180, user_id=1)

    assert "POL-" in result["report"]["suggestedAction"]
    assert any(item["type"] == "policy"
               for item in result["report"]["evidence"])


def test_unknown_supplier_rejected():
    service, _, _ = _service()

    try:
        service.review("NOPE", 180, user_id=1)
    except ValueError as exc:
        assert "没有采购记录" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_force_review_creates_new_report(monkeypatch):
    calls = []

    def _post(*args, **kwargs):
        calls.append(kwargs.get("json"))
        return FakeResponse(True)

    monkeypatch.setattr("app.supplier_risk.service.httpx.post", _post)
    repo = FakeRepo()
    repo.existing = {"id": 1, "finding": "已有报告", "eventId": "old"}
    service, _, _ = _service(repo=repo)

    result = service.review("S-001", 180, user_id=1, force=True)

    assert result["reused"] is False
    assert calls[0]["eventId"] != "old"


def test_batch_review_high_risk(monkeypatch):
    monkeypatch.setattr("app.supplier_risk.service.httpx.post",
                        lambda *a, **k: FakeResponse(True))
    service, _, _ = _service()

    result = service.review_high_risk(180, 5, "critical", user_id=1)

    assert result["count"] == 1
    assert result["reviewed"] == 1
    assert result["failed"] == 0
    assert result["results"][0]["supplierCode"] == "S-001"
    assert result["results"][0]["reused"] is False
