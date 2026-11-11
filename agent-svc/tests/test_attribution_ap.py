"""应付发票归因测试：价差/异常规则、财务可见性与事件路由。"""

import json
from datetime import datetime, timezone
from uuid import uuid4

import app.attribution.service as svc
from app.attribution.rules import RuleEngine
from app.attribution.service import AttributionService
from app.events.consumer import BINDING_KEYS, make_handler
from app.events.envelope import EventEnvelope

RO_DSN = "postgresql://nobody:x@127.0.0.1:5432/none"
INVOICE_EVENT = "erp.invoice.received"


def make_invoice(match_status, lines, invoice_no="INV-001",
                 po_no="PO-2024-0157"):
    payload = {
        "invoiceId": 1, "invoiceNo": invoice_no, "supplierId": 3,
        "poId": 2, "poNo": po_no, "matchStatus": match_status,
        "amountTotal": 1200.00, "lines": lines,
    }
    return EventEnvelope(uuid4(), INVOICE_EVENT, datetime.now(timezone.utc),
                         "erp-ap", invoice_no, 1, payload)


def evaluate(match_status, lines):
    return RuleEngine(RO_DSN).evaluate(make_invoice(match_status, lines))


# ---- 规则：价差 / 异常 / 正常 ----

def test_invoice_variance_hits_at_threshold_with_finance_role():
    hits = evaluate("VARIANCE", [
        {"poLineId": 1, "materialId": 5, "invoiceQty": 10,
         "poPrice": 100, "invoicePrice": 130, "amountDiff": 300.0},
        {"poLineId": 2, "materialId": 6, "invoiceQty": 4,
         "poPrice": 100, "invoicePrice": 150, "amountDiff": 200.0},
    ])
    assert len(hits) == 1
    hit = hits[0]
    assert hit.rule_code == "invoice_variance"
    assert hit.severity == "warn"
    assert hit.aggregate_id == "INV-001"
    assert "finance" in hit.visible_to_roles
    assert hit.context["amountDiff"] == 500.0
    assert "INV-001" in hit.finding and "PO-2024-0157" in hit.finding
    assert "供应商确认" in hit.finding


def test_invoice_variance_below_threshold_no_hit():
    hits = evaluate("VARIANCE", [
        {"poLineId": 1, "materialId": 5, "invoiceQty": 1,
         "poPrice": 100, "invoicePrice": 599.99, "amountDiff": 499.99},
    ])
    assert hits == []


def test_invoice_exception_hits_with_finance_role():
    hits = evaluate("EXCEPTION", [
        {"poLineId": 1, "materialId": 5, "invoiceQty": 10,
         "poPrice": 100, "invoicePrice": 106, "amountDiff": 60.0,
         "matchStatus": "QTY_OVER"},
    ])
    assert len(hits) == 1
    hit = hits[0]
    assert hit.rule_code == "invoice_exception"
    assert hit.severity == "critical"
    assert "finance" in hit.visible_to_roles
    assert "INV-001" in hit.finding and "PO-2024-0157" in hit.finding
    assert "三单匹配异常" in hit.finding


def test_invoice_matched_no_hit():
    assert evaluate("MATCHED", [
        {"poLineId": 1, "materialId": 5, "invoiceQty": 10,
         "poPrice": 100, "invoicePrice": 100, "amountDiff": 0},
    ]) == []


# ---- 消费路由：事件走既有归因回调，一次且仅一次 ----

def test_consumer_routes_invoice_event_once():
    calls = []
    raw = json.dumps({
        "eventId": str(uuid4()),
        "eventType": INVOICE_EVENT,
        "occurredAt": "2026-11-11T10:00:00+08:00",
        "source": "erp-ap",
        "aggregateId": "INV-001",
        "version": 1,
        "payload": {
            "invoiceId": 1, "invoiceNo": "INV-001", "poNo": "PO-2024-0157",
            "matchStatus": "VARIANCE",
            "lines": [{"poLineId": 1, "materialId": 5, "amountDiff": 600.0}],
        },
    }).encode()
    handler = make_handler(lambda env: calls.append(env) or True)

    assert handler(raw, redelivered=False) == "ack"
    assert len(calls) == 1
    assert calls[0].event_type == INVOICE_EVENT
    assert calls[0].payload["matchStatus"] == "VARIANCE"
    assert INVOICE_EVENT in BINDING_KEYS


# ---- 报告输出：模型漏给财务角色时服务层补齐 ----

class FakeGraph:
    def invoke(self, state):
        return {"report": {
            "finding": "发票 INV-001 存在单价差异",
            "evidence": [{"type": "query", "ref": "ap_invoice_match", "note": "三单匹配"}],
            "hypotheses": [{"cause": "订单未及时调价", "confidence": 0.6}],
            "suggested_action": "与供应商确认价差后决定是否放行",
            "visible_to_roles": ["purchase_manager"],
        }}


class FakeAudit:
    def start_run(self, run_id, user_id, mode="interactive"):
        pass

    def tool_call(self, *args, **kwargs):
        pass


class FakeStore:
    def save_case(self, *args, **kwargs):
        pass


class CapturedPost:
    def __init__(self):
        self.payloads = []

    def __call__(self, url, headers=None, json=None, timeout=None):
        self.payloads.append(json)

        class Resp:
            status_code = 201

            def raise_for_status(self):
                pass

        return Resp()


def test_report_keeps_finance_visible(monkeypatch):
    service = AttributionService(
        rule_engine=RuleEngine(RO_DSN), llm=None, tools=None,
        audit=FakeAudit(), kb_store=FakeStore(),
        erp_base_url="http://erp.test", internal_token="t")
    service._graph = FakeGraph()
    fake_post = CapturedPost()
    monkeypatch.setattr(service, "already_reported",
                        lambda event_id, rule_code, aggregate_id: False)
    monkeypatch.setattr(svc.httpx, "post", fake_post)

    envelope = make_invoice("VARIANCE", [
        {"poLineId": 1, "materialId": 5, "amountDiff": 600.0}])
    assert service.handle_event(envelope) is True

    payload = fake_post.payloads[0]
    assert payload["ruleCode"] == "invoice_variance"
    assert "finance" in payload["visibleToRoles"]
    assert "purchase_manager" in payload["visibleToRoles"]
