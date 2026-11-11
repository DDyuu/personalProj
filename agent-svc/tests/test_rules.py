import os
from datetime import date, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from app.attribution.rules import RuleEngine
from app.events.envelope import EventEnvelope

RO_DSN = os.environ.get(
    "AGENT_TEST_RO_DSN",
    "postgresql://erp_agent_ro:change_me_ro@127.0.0.1:5432/erp")


def _try_pg() -> bool:
    try:
        psycopg.connect(RO_DSN, connect_timeout=2).close()
        return True
    except Exception:
        return False


requires_pg = pytest.mark.skipif(not _try_pg(), reason="local postgres not available")


def envelope(event_type, aggregate, payload):
    return EventEnvelope(uuid4(), event_type, datetime.now(), "erp-trade",
                         aggregate, 1, payload)


# ---- R2 / R3：只看 payload，无需数据库 ----

def test_price_rule_fires_on_10pct_deviation():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "grnUnitPrice": 12.0, "poUnitPrice": 10.0}]}))
    assert any(h.rule_code == "R2_PRICE" and h.severity == "critical" for h in hits)
    assert hits[0].aggregate_id == "GRN-TEST:5"


def test_price_rule_warns_between_thresholds():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "grnUnitPrice": 10.6, "poUnitPrice": 10.0}]}))
    assert any(h.rule_code == "R2_PRICE" and h.severity == "warn" for h in hits)


def test_price_rule_silent_below_threshold():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "grnUnitPrice": 10.2, "poUnitPrice": 10.0}]}))
    assert not any(h.rule_code == "R2_PRICE" for h in hits)


def test_same_grn_lines_get_distinct_aggregate_ids():
    """同一 GRN 多行（多物料）必须各自成一份报告，不能被唯一键吞掉。"""
    line = {"qty": 60.0, "poQty": 50.0, "poRemainingQty": 50.0,
            "grnUnitPrice": 12.0, "poUnitPrice": 10.0}
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [dict(line, materialId=5), dict(line, materialId=6)]}))
    r3 = [h for h in hits if h.rule_code == "R3_QTY_OVER"]
    assert [h.aggregate_id for h in r3] == ["GRN-TEST:5", "GRN-TEST:6"]


def test_qty_over_rule_fires_when_over_remaining():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "qty": 60.0, "poQty": 100.0,
                   "poRemainingQty": 50.0,
                   "grnUnitPrice": 10.0, "poUnitPrice": 10.0}]}))
    hit = next(h for h in hits if h.rule_code == "R3_QTY_OVER")
    assert hit.severity == "warn"
    assert hit.aggregate_id == "GRN-TEST:5"
    assert "剩余量" in hit.finding


def test_qty_rule_silent_within_remaining():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "qty": 50.0, "poQty": 100.0,
                   "poRemainingQty": 50.0,
                   "grnUnitPrice": 10.0, "poUnitPrice": 10.0}]}))
    assert not any(h.rule_code == "R3_QTY_OVER" for h in hits)


def test_qty_over_rule_accumulates_across_two_receipts():
    """分两次收货：第一次剩余量足够不命中，第二次剩余量不足才命中。"""
    first = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-A", {
        "lines": [{"materialId": 5, "qty": 30.0, "poQty": 100.0,
                   "poRemainingQty": 30.0,
                   "grnUnitPrice": 10.0, "poUnitPrice": 10.0}]}))
    assert not any(h.rule_code == "R3_QTY_OVER" for h in first)

    second = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-B", {
        "lines": [{"materialId": 5, "qty": 30.0, "poQty": 100.0,
                   "poRemainingQty": 20.0,
                   "grnUnitPrice": 10.0, "poUnitPrice": 10.0}]}))
    hits = [h for h in second if h.rule_code == "R3_QTY_OVER"]
    assert len(hits) == 1 and hits[0].aggregate_id == "GRN-B:5"


def test_qty_rule_falls_back_to_po_qty_without_remaining():
    hits = RuleEngine(RO_DSN).evaluate(envelope("erp.grn.posted", "GRN-TEST", {
        "lines": [{"materialId": 5, "qty": 60.0, "poQty": 50.0,
                   "grnUnitPrice": 10.0, "poUnitPrice": 10.0}]}))
    assert any(h.rule_code == "R3_QTY_OVER" for h in hits)


def test_unknown_event_yields_no_hits():
    assert RuleEngine(RO_DSN).evaluate(envelope("erp.unknown", "X", {})) == []


# ---- R1 / R4 / R5：真实视图集成用例 ----

def _query(sql, params=()):
    with psycopg.connect(RO_DSN) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


@requires_pg
def test_delivery_risk_fires_on_overdue_open_po():
    rows = _query(
        "SELECT o.po_no FROM erp.po_order o JOIN erp.po_line l ON l.po_id = o.id "
        "WHERE o.expected_date < current_date "
        "GROUP BY o.id HAVING SUM(l.qty) > COALESCE(SUM(l.received_qty), 0) "
        "ORDER BY o.id LIMIT 1")
    if not rows:
        pytest.skip("no overdue open PO in local db")
    hits = RuleEngine(RO_DSN).evaluate(
        envelope("erp.po.approved", rows[0][0], {}))
    assert hits and hits[0].rule_code == "R1_DELIVERY_RISK"
    assert hits[0].severity == "warn"
    assert hits[0].context["openQty"] > 0


@requires_pg
def test_delivery_risk_fires_when_due_within_three_days():
    expected = date.today() + timedelta(days=2)
    rows = _query(
        "SELECT o.po_no FROM erp.po_order o JOIN erp.po_line l ON l.po_id = o.id "
        "WHERE o.expected_date = %s "
        "GROUP BY o.id HAVING SUM(l.qty) > COALESCE(SUM(l.received_qty), 0) "
        "ORDER BY o.id LIMIT 1", (expected,))
    if not rows:
        pytest.skip("no PO due within three days and still open")
    hits = RuleEngine(RO_DSN).evaluate(
        envelope("erp.po.approved", rows[0][0], {}))
    assert hits and hits[0].severity == "info"


@requires_pg
def test_slow_moving_rule_matches_view_rows():
    expected_rows = _query(
        "SELECT material_code, days_since_last_out FROM sem.v_material_slow_moving "
        "WHERE days_since_last_out > 90 LIMIT 5")
    if not expected_rows:
        pytest.skip("no slow moving material in local db")
    hits = [h for h in RuleEngine(RO_DSN).evaluate(
        envelope("erp.stock.snapshot", "2026-11-11", {}))
        if h.rule_code == "R4_SLOW_MOVING"]
    assert hits, "R4 should hit when the view has slow moving rows"
    codes = {h.aggregate_id for h in hits}
    assert {row[0] for row in expected_rows} <= codes
    for hit in hits:
        assert hit.severity in ("warn", "critical")
        assert {"materialCode", "ageDays", "amount"} <= set(hit.context)


@requires_pg
def test_turnover_drop_rule_returns_structure():
    hits = [h for h in RuleEngine(RO_DSN).evaluate(
        envelope("erp.stock.snapshot", "2026-11-11", {}))
        if h.rule_code == "R5_TURNOVER_DROP"]
    for hit in hits:
        assert hit.severity == "info"
        assert hit.context["stockAmount"] > 5000
        assert {"materialCode", "month", "stockAmount"} <= set(hit.context)


def test_snapshot_rule_raises_on_db_error(monkeypatch):
    """查库失败必须抛出让消费者重投，不能吞成空列表（否则 ack 后永久无报告）。"""
    def raise_operational_error(*args, **kwargs):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(psycopg, "connect", raise_operational_error)
    engine = RuleEngine("postgresql://nobody:x@127.0.0.1:5432/erp")
    with pytest.raises(psycopg.Error):
        engine.evaluate(envelope("erp.stock.snapshot", "2026-11-11", {}))
