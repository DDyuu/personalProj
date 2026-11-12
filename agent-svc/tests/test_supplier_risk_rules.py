from app.supplier_risk.rules import assess, fallback_report


def _metrics(**overrides):
    base = {
        "supplierCode": "S-001",
        "supplierName": "华东紧固件",
        "poCount": 10,
        "receivedPoCount": 8,
        "onTimeRate": 0.95,
        "lateCount": 0,
        "maxOverdueDays": 0,
        "priceVarCount": 0,
        "maxPriceDev": 0.0,
        "invoiceVarCount": 0,
        "invoiceExceptionCount": 0,
        "deliverySamples": [],
        "priceSamples": [],
        "invoiceSamples": [],
    }
    base.update(overrides)
    return base


def test_low_on_time_rate_is_critical():
    result = assess(_metrics(onTimeRate=0.65), 180)

    assert result.level == "critical"
    assert any("及时率" in reason for reason in result.reasons)
    assert "65.0%" in result.finding


def test_price_deviation_thresholds():
    assert assess(_metrics(maxPriceDev=4.9), 180).level == "info"
    assert assess(_metrics(maxPriceDev=6.0), 180).level == "warn"
    assert assess(_metrics(maxPriceDev=12.0), 180).level == "critical"


def test_overdue_days_thresholds():
    assert assess(_metrics(maxOverdueDays=4), 180).level == "info"
    assert assess(_metrics(maxOverdueDays=6), 180).level == "warn"
    assert assess(_metrics(maxOverdueDays=20), 180).level == "critical"


def test_invoice_exception_is_critical():
    result = assess(_metrics(invoiceVarCount=1, invoiceExceptionCount=1), 180)

    assert result.level == "critical"
    assert any("发票" in reason for reason in result.reasons)


def test_fallback_report_contains_policy_and_action():
    metrics = _metrics(maxOverdueDays=20, maxPriceDev=12.0,
                       deliverySamples=[{"poNo": "PO-1"}],
                       priceSamples=[{"grnNo": "GRN-1"}])
    assessment = assess(metrics, 180)
    policies = [{"doc_code": "POL-SUP-001", "section": "6.1",
                 "content": "及时率低于 80% 列为预警供应商"}]

    report = fallback_report(metrics, assessment, policies,
                             trigger={"ref": "INV-1", "note": "发票差异"})

    assert report["evidence"]
    assert any(item["type"] == "policy" for item in report["evidence"])
    assert "POL-" in report["suggested_action"]
    assert report["visible_to_roles"] == ["buyer", "purchase_manager", "finance"]
    assert 1 <= len(report["hypotheses"]) <= 3
