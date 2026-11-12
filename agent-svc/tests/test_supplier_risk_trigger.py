from datetime import datetime
from uuid import uuid4

from app.events.envelope import EventEnvelope
from app.supplier_risk import trigger


class FakeService:
    def __init__(self, code="S-001"):
        self.code = code
        self.reviews = []

    def supplier_by_invoice(self, invoice_no):
        return self.code

    def supplier_by_grn(self, grn_no):
        return self.code

    def review(self, code, days, user_id=0, event_id=None, trigger=None):
        self.reviews.append({"code": code, "days": days, "user_id": user_id,
                             "event_id": event_id, "trigger": trigger})
        return {"report": {"finding": "ok"}}


def _envelope(event_type, payload, aggregate_id="AGG-1"):
    return EventEnvelope(
        event_id=uuid4(), event_type=event_type,
        occurred_at=datetime.now(), source="test",
        aggregate_id=aggregate_id, version=1, payload=payload)


def test_invoice_variance_triggers_review(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(trigger, "build_service", lambda: service)

    trigger.maybe_review_supplier(_envelope("erp.invoice.received", {
        "invoiceNo": "INV-1", "matchStatus": "VARIANCE"}))

    assert len(service.reviews) == 1
    assert service.reviews[0]["code"] == "S-001"
    assert service.reviews[0]["trigger"]["ref"] == "INV-1"


def test_matched_invoice_does_not_trigger(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(trigger, "build_service", lambda: service)

    trigger.maybe_review_supplier(_envelope("erp.invoice.received", {
        "invoiceNo": "INV-1", "matchStatus": "MATCHED"}))

    assert service.reviews == []


def test_grn_price_deviation_triggers_review(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(trigger, "build_service", lambda: service)

    trigger.maybe_review_supplier(_envelope("erp.grn.posted", {
        "grnNo": "GRN-1",
        "lines": [{"poUnitPrice": 10, "grnUnitPrice": 12}]}))

    assert len(service.reviews) == 1
    assert service.reviews[0]["trigger"]["ref"] == "GRN-1"


def test_grn_without_deviation_does_not_trigger(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(trigger, "build_service", lambda: service)

    trigger.maybe_review_supplier(_envelope("erp.grn.posted", {
        "grnNo": "GRN-1",
        "lines": [{"poUnitPrice": 10, "grnUnitPrice": 10.2}]}))

    assert service.reviews == []


def test_unknown_supplier_is_skipped(monkeypatch):
    service = FakeService(code=None)
    monkeypatch.setattr(trigger, "build_service", lambda: service)

    trigger.maybe_review_supplier(_envelope("erp.invoice.received", {
        "invoiceNo": "INV-1", "matchStatus": "EXCEPTION"}))

    assert service.reviews == []
