"""供应商风险的事件自动触发。

主归因流程完成后 best-effort 执行：自动复核失败只记日志，
不影响原事件消费与已有归因报告。
"""

from __future__ import annotations

import logging

from app.config import settings
from app.events.envelope import EventEnvelope
from app.supplier_risk.service import build_service

log = logging.getLogger(__name__)


def handle_with_supplier_review(envelope: EventEnvelope) -> bool:
    from app.attribution.service import handle_event

    ok = handle_event(envelope)
    try:
        maybe_review_supplier(envelope)
    except Exception:
        log.warning("supplier risk auto review failed for %s",
                    envelope.event_id, exc_info=True)
    return ok


def maybe_review_supplier(envelope: EventEnvelope) -> None:
    if envelope.event_type == "erp.invoice.received":
        payload = envelope.payload or {}
        status = str(payload.get("matchStatus") or "").upper()
        if status not in ("VARIANCE", "EXCEPTION"):
            return
        invoice_no = str(payload.get("invoiceNo") or envelope.aggregate_id)
        service = build_service()
        code = payload.get("supplierCode") or service.supplier_by_invoice(invoice_no)
        if not code:
            log.info("supplier not found for invoice %s", invoice_no)
            return
        service.review(
            code, settings.supplier_risk_days, user_id=0,
            event_id=str(envelope.event_id),
            trigger={"ref": invoice_no, "note": f"发票状态 {status} 自动触发复核"})
        return

    if envelope.event_type == "erp.grn.posted":
        payload = envelope.payload or {}
        threshold = settings.supplier_price_warn_pct
        deviated = False
        for line in payload.get("lines") or []:
            try:
                po_price = float(line.get("poUnitPrice") or 0)
                grn_price = float(line.get("grnUnitPrice") or 0)
            except (TypeError, ValueError):
                continue
            if po_price > 0 and abs(grn_price - po_price) / po_price * 100 > threshold:
                deviated = True
                break
        if not deviated:
            return
        grn_no = str(payload.get("grnNo") or envelope.aggregate_id)
        service = build_service()
        code = payload.get("supplierCode") or service.supplier_by_grn(grn_no)
        if not code:
            log.info("supplier not found for grn %s", grn_no)
            return
        service.review(
            code, settings.supplier_risk_days, user_id=0,
            event_id=str(envelope.event_id),
            trigger={"ref": grn_no, "note": "收货价差自动触发复核"})
