"""供应商风险的只读数据访问。

全部使用固定参数化 SQL：只读账号没有 erp 业务表写权限，
供应商指标也不接受任何外部 SQL 片段。
"""

from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from app.config import settings


def _f(value) -> float | None:
    return float(value) if value is not None else None


def _i(value) -> int:
    return int(value or 0)


class SupplierRiskRepository:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _connect(self):
        return psycopg.connect(
            self._dsn,
            options="-c default_transaction_read_only=on",
            row_factory=dict_row,
        )

    def list_suppliers(self, days: int = 180, limit: int = 50) -> list[dict]:
        days = max(1, min(int(days), 730))
        limit = max(1, min(int(limit), 200))
        sql = """
WITH period_po AS (
  SELECT o.id, o.supplier_id, o.expected_date, o.total_amount,
         (SELECT min(r.receipt_date) FROM erp.grn_receipt r WHERE r.po_id = o.id)
           AS first_receipt_date,
         (SELECT coalesce(sum(l.qty - l.received_qty), 0)
            FROM erp.po_line l WHERE l.po_id = o.id) AS open_qty
  FROM erp.po_order o
  WHERE o.order_date >= CURRENT_DATE - %s::int
),
perf AS (
  SELECT s.id AS supplier_id, s.code AS supplier_code, s.name AS supplier_name,
         count(p.id) AS po_count,
         count(p.first_receipt_date) AS received_po_count,
         count(*) FILTER (WHERE p.first_receipt_date IS NOT NULL
                            AND p.expected_date IS NOT NULL
                            AND p.first_receipt_date <= p.expected_date) AS on_time_count,
         coalesce(sum(p.total_amount), 0) AS total_amount
  FROM erp.md_supplier s
  LEFT JOIN period_po p ON p.supplier_id = s.id
  WHERE s.status = 'ACTIVE'
  GROUP BY s.id, s.code, s.name
  HAVING count(p.id) > 0
),
delivery AS (
  SELECT p.supplier_id,
         count(*) FILTER (
           WHERE (p.first_receipt_date IS NOT NULL AND p.expected_date IS NOT NULL
                  AND p.first_receipt_date > p.expected_date)
              OR (p.first_receipt_date IS NULL AND p.expected_date < CURRENT_DATE)
         ) AS late_count,
         coalesce(max(GREATEST(
           CASE WHEN p.expected_date IS NULL THEN 0
                WHEN p.first_receipt_date IS NOT NULL
                  THEN (p.first_receipt_date - p.expected_date)
                ELSE (CURRENT_DATE - p.expected_date) END, 0)), 0) AS max_overdue_days
  FROM period_po p
  GROUP BY p.supplier_id
),
price AS (
  SELECT o.supplier_id,
         count(*) AS price_var_count,
         coalesce(max(abs(gl.unit_price - pl.unit_price) / pl.unit_price * 100), 0)
           AS max_price_dev
  FROM erp.grn_line gl
  JOIN erp.grn_receipt g ON g.id = gl.grn_id
  JOIN erp.po_order o ON o.id = g.po_id
  JOIN erp.po_line pl ON pl.id = gl.po_line_id
  WHERE g.receipt_date >= CURRENT_DATE - %s::int
    AND g.status = 'POSTED'
    AND pl.unit_price > 0
    AND abs(gl.unit_price - pl.unit_price) / pl.unit_price * 100 > %s
  GROUP BY o.supplier_id
),
invoice AS (
  SELECT s.id AS supplier_id,
         count(*) FILTER (WHERE ai.status IN ('VARIANCE', 'EXCEPTION'))
           AS invoice_var_count,
         count(*) FILTER (WHERE ai.status = 'EXCEPTION') AS invoice_exception_count
  FROM sem.v_ap_invoice ai
  JOIN erp.md_supplier s ON s.code = ai.supplier_code
  WHERE ai.invoice_date >= CURRENT_DATE - %s::int
  GROUP BY s.id
)
SELECT p.supplier_code, p.supplier_name, p.po_count, p.received_po_count,
       p.on_time_count,
       CASE WHEN p.received_po_count > 0
            THEN round(p.on_time_count::numeric / p.received_po_count, 4)
            ELSE NULL END AS on_time_rate,
       p.total_amount,
       coalesce(d.late_count, 0) AS late_count,
       coalesce(d.max_overdue_days, 0) AS max_overdue_days,
       coalesce(pr.price_var_count, 0) AS price_var_count,
       round(coalesce(pr.max_price_dev, 0), 2) AS max_price_dev,
       coalesce(i.invoice_var_count, 0) AS invoice_var_count,
       coalesce(i.invoice_exception_count, 0) AS invoice_exception_count
FROM perf p
LEFT JOIN delivery d ON d.supplier_id = p.supplier_id
LEFT JOIN price pr ON pr.supplier_id = p.supplier_id
LEFT JOIN invoice i ON i.supplier_id = p.supplier_id
ORDER BY p.supplier_name
LIMIT %s
"""
        with self._connect() as conn:
            rows = conn.execute(
                sql, (days, days, settings.supplier_price_warn_pct, days, limit)
            ).fetchall()
        return [self._row(row) for row in rows]

    def supplier_metrics(self, supplier_code: str, days: int = 180) -> dict | None:
        code = (supplier_code or "").strip()
        if not code:
            return None
        row = next((item for item in self.list_suppliers(days, 500)
                    if item["supplierCode"] == code), None)
        if row is None:
            return None
        days = max(1, min(int(days), 730))
        with self._connect() as conn:
            pos = conn.execute("""
                SELECT o.po_no, o.order_date, o.expected_date, o.status,
                       (SELECT min(r.receipt_date) FROM erp.grn_receipt r
                         WHERE r.po_id = o.id) AS first_receipt_date,
                       (SELECT coalesce(sum(l.qty - l.received_qty), 0)
                          FROM erp.po_line l WHERE l.po_id = o.id) AS open_qty,
                       CASE WHEN o.expected_date IS NULL THEN 0
                            WHEN (SELECT min(r.receipt_date) FROM erp.grn_receipt r
                                   WHERE r.po_id = o.id) IS NOT NULL
                              THEN GREATEST((SELECT min(r.receipt_date)
                                              FROM erp.grn_receipt r
                                              WHERE r.po_id = o.id) - o.expected_date, 0)
                            ELSE GREATEST(CURRENT_DATE - o.expected_date, 0) END
                         AS overdue_days
                FROM erp.po_order o
                JOIN erp.md_supplier s ON s.id = o.supplier_id
                WHERE s.code = %s AND o.order_date >= CURRENT_DATE - %s::int
                ORDER BY o.expected_date NULLS LAST
                LIMIT 10
            """, (code, days)).fetchall()
            price_samples = conn.execute("""
                SELECT o.po_no, g.grn_no, g.receipt_date,
                       m.code AS material_code, m.name AS material_name,
                       gl.unit_price AS grn_price, pl.unit_price AS po_price,
                       round(abs(gl.unit_price - pl.unit_price) / pl.unit_price * 100, 2)
                         AS deviation_pct
                FROM erp.grn_line gl
                JOIN erp.grn_receipt g ON g.id = gl.grn_id
                JOIN erp.po_order o ON o.id = g.po_id
                JOIN erp.md_supplier s ON s.id = o.supplier_id
                JOIN erp.po_line pl ON pl.id = gl.po_line_id
                JOIN erp.md_material m ON m.id = gl.material_id
                WHERE s.code = %s AND g.receipt_date >= CURRENT_DATE - %s::int
                  AND g.status = 'POSTED' AND pl.unit_price > 0
                  AND abs(gl.unit_price - pl.unit_price) / pl.unit_price * 100 > %s
                ORDER BY deviation_pct DESC, g.receipt_date DESC
                LIMIT 10
            """, (code, days, settings.supplier_price_warn_pct)).fetchall()
            invoices = conn.execute("""
                SELECT invoice_no, po_no, invoice_date, status_cn,
                       variance_count, exception_count
                FROM sem.v_ap_invoice
                WHERE supplier_code = %s
                  AND invoice_date >= CURRENT_DATE - %s::int
                  AND status IN ('VARIANCE', 'EXCEPTION')
                ORDER BY invoice_date DESC
                LIMIT 10
            """, (code, days)).fetchall()
        row["deliverySamples"] = [{
            "poNo": item["po_no"],
            "orderDate": str(item["order_date"]),
            "expectedDate": str(item["expected_date"]) if item["expected_date"] else None,
            "status": item["status"],
            "firstReceiptDate": (str(item["first_receipt_date"])
                                 if item["first_receipt_date"] else None),
            "openQty": _f(item["open_qty"]),
            "overdueDays": _i(item["overdue_days"]),
        } for item in pos]
        row["priceSamples"] = [{
            "poNo": item["po_no"],
            "grnNo": item["grn_no"],
            "receiptDate": str(item["receipt_date"]),
            "materialCode": item["material_code"],
            "materialName": item["material_name"],
            "grnPrice": _f(item["grn_price"]),
            "poPrice": _f(item["po_price"]),
            "deviationPct": _f(item["deviation_pct"]),
        } for item in price_samples]
        row["invoiceSamples"] = [{
            "invoiceNo": item["invoice_no"],
            "poNo": item["po_no"],
            "invoiceDate": str(item["invoice_date"]),
            "statusCn": item["status_cn"],
            "varianceCount": _i(item["variance_count"]),
            "exceptionCount": _i(item["exception_count"]),
        } for item in invoices]
        return row

    @staticmethod
    def _row(row: dict) -> dict:
        return {
            "supplierCode": row["supplier_code"],
            "supplierName": row["supplier_name"],
            "poCount": _i(row["po_count"]),
            "receivedPoCount": _i(row["received_po_count"]),
            "onTimeCount": _i(row["on_time_count"]),
            "onTimeRate": _f(row["on_time_rate"]),
            "totalAmount": _f(row["total_amount"]),
            "lateCount": _i(row["late_count"]),
            "maxOverdueDays": _i(row["max_overdue_days"]),
            "priceVarCount": _i(row["price_var_count"]),
            "maxPriceDev": _f(row["max_price_dev"]),
            "invoiceVarCount": _i(row["invoice_var_count"]),
            "invoiceExceptionCount": _i(row["invoice_exception_count"]),
        }

    def supplier_by_invoice(self, invoice_no: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT supplier_code FROM sem.v_ap_invoice WHERE invoice_no = %s LIMIT 1",
                (invoice_no,)).fetchone()
        return row["supplier_code"] if row else None

    def supplier_by_grn(self, grn_no: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT s.code FROM erp.grn_receipt g "
                "JOIN erp.po_order o ON o.id = g.po_id "
                "JOIN erp.md_supplier s ON s.id = o.supplier_id "
                "WHERE g.grn_no = %s LIMIT 1", (grn_no,)).fetchone()
        return row["code"] if row else None

    def report_by_event_id(self, event_id) -> dict | None:
        with self._connect() as conn:
            row = conn.execute("""
                SELECT id, run_id, event_id, event_type, aggregate_id, rule_code,
                       severity, finding, evidence, hypotheses, suggested_action,
                       visible_to_roles, created_at
                FROM erp.agent_report
                WHERE event_id = %s::uuid AND event_type = 'supplier.risk.review'
                ORDER BY id DESC LIMIT 1
            """, (str(event_id),)).fetchone()
        return self._report_row(row) if row else None

    def list_reports(self, role: str = "admin", limit: int = 20) -> list[dict]:
        limit = max(1, min(int(limit), 100))
        with self._connect() as conn:
            rows = conn.execute("""
                SELECT id, run_id, event_id, event_type, aggregate_id, rule_code,
                       severity, finding, evidence, hypotheses, suggested_action,
                       visible_to_roles, created_at
                FROM erp.agent_report
                WHERE event_type = 'supplier.risk.review'
                  AND (%s = 'admin' OR cardinality(visible_to_roles) = 0
                       OR %s = ANY(visible_to_roles))
                ORDER BY created_at DESC
                LIMIT %s
            """, (role, role, limit)).fetchall()
        return [self._report_row(row) for row in rows]

    @staticmethod
    def _report_row(row: dict) -> dict:
        return {
            "id": row["id"],
            "runId": str(row["run_id"]) if row["run_id"] else None,
            "eventId": str(row["event_id"]),
            "aggregateId": row["aggregate_id"],
            "ruleCode": row["rule_code"],
            "severity": row["severity"],
            "finding": row["finding"],
            "evidence": row["evidence"] or [],
            "hypotheses": row["hypotheses"] or [],
            "suggestedAction": row["suggested_action"],
            "visibleToRoles": row["visible_to_roles"] or [],
            "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
        }
