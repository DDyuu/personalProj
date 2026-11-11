"""SQL 规则筛：事件到达后先跑确定性规则，命中才进归因子图。

每条规则都是 (事件, 只读连接) -> RuleHit 列表的纯函数，便于逐条穷举测试；
只有需要查库的规则才用到连接。规则不做任何解释性工作，
finding 只描述事实（谁、多少、超了多少），解释留给子图。

SQL 以 deploy/initdb 的真实视图为准：
- sem.v_material_slow_moving: inventory_amount / days_since_last_out
- sem.v_inventory_turnover:  outbound_cost
- sem.v_inventory_batch:      amount
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

import psycopg

from app.config import settings
from app.events.envelope import EventEnvelope

log = logging.getLogger(__name__)

DELIVERY_WARN_DAYS = 3
SLOW_MOVING_CRITICAL_DAYS = 180
R5_DROP_RATIO = 0.4          # 当月低于上月的 40%，即环比降幅超 60%
R5_MIN_STOCK_AMOUNT = 5000.0
RULE_TOP_N = 10
INVOICE_VARIANCE_MIN_DIFF = 500.0
INVOICE_EXCEPTION_SEVERITY = "critical"   # 既有 severity 最高档，对应财务口径 HIGH 及以上
INVOICE_VARIANCE_SEVERITY = "warn"        # 既有 severity 中间档，对应财务口径 MEDIUM


@dataclass
class RuleHit:
    rule_code: str
    severity: str          # info | warn | critical
    aggregate_id: str
    finding: str
    context: dict = field(default_factory=dict)
    visible_to_roles: list[str] = field(default_factory=list)


# ---- R1 交付风险：PO 审批后逾期未收齐 / 3 日内到期未收齐 ----
def rule_delivery_risk(envelope: EventEnvelope, conn: psycopg.Connection) -> list[RuleHit]:
    po_no = envelope.aggregate_id
    with conn.cursor() as cur:
        cur.execute(
            "SELECT o.expected_date, "
            "       SUM(l.qty) - COALESCE(SUM(l.received_qty), 0) AS open_qty "
            "FROM erp.po_order o JOIN erp.po_line l ON l.po_id = o.id "
            "WHERE o.po_no = %s GROUP BY o.id", (po_no,))
        row = cur.fetchone()
    if row is None:
        return []
    expected = row[0]
    open_qty = float(row[1]) if row[1] is not None else 0.0
    if open_qty <= 0 or expected is None:
        return []
    today = date.today()
    context = {"poNo": po_no, "expectedDate": str(expected), "openQty": open_qty}
    if today > expected:
        return [RuleHit(
            "R1_DELIVERY_RISK", "warn", po_no,
            f"采购单 {po_no} 已过预计交付日（{expected}）仍未收齐，"
            f"未交数量 {open_qty:g}",
            context, ["purchase_manager"])]
    if (expected - today).days <= DELIVERY_WARN_DAYS:
        return [RuleHit(
            "R1_DELIVERY_RISK", "info", po_no,
            f"采购单 {po_no} 将于 {DELIVERY_WARN_DAYS} 日内到期（{expected}），尚未收齐，"
            f"未交数量 {open_qty:g}",
            context, ["purchase_manager"])]
    return []


# ---- R2 价格异常 / R3 超收：GRN 过账事件逐行检查（payload 即可判定，不查库） ----
def rule_price_and_qty(envelope: EventEnvelope,
                       conn: psycopg.Connection | None = None) -> list[RuleHit]:
    hits: list[RuleHit] = []
    grn_no = envelope.aggregate_id
    for line in envelope.payload.get("lines", []):
        material_id = line.get("materialId")
        # 同一 GRN 可有多行（多物料），聚合维度必须带物料，
        # 否则唯一键 (event_id, rule_code, aggregate_id) 会把多行报告吞成一条。
        aggregate_id = f"{grn_no}:{material_id}"
        grn_price = float(line["grnUnitPrice"])
        po_price = float(line["poUnitPrice"])
        if po_price > 0:
            deviation_pct = abs(grn_price - po_price) / po_price * 100
            if deviation_pct > settings.attribution_price_block_pct:
                hits.append(RuleHit(
                    "R2_PRICE", "critical", aggregate_id,
                    f"收货单 {grn_no} 行单价 {grn_price:g} 与采购单单价 {po_price:g} "
                    f"偏差 {deviation_pct:.1f}%，超过 {settings.attribution_price_block_pct:g}% 红线",
                    {"grnNo": grn_no, "materialId": material_id,
                     "grnUnitPrice": grn_price,
                     "poUnitPrice": po_price, "deviationPct": round(deviation_pct, 2)},
                    ["purchase_manager"]))
            elif deviation_pct > settings.attribution_price_warn_pct:
                hits.append(RuleHit(
                    "R2_PRICE", "warn", aggregate_id,
                    f"收货单 {grn_no} 行单价 {grn_price:g} 与采购单单价 {po_price:g} "
                    f"偏差 {deviation_pct:.1f}%，超过 {settings.attribution_price_warn_pct:g}% 提示线",
                    {"grnNo": grn_no, "materialId": material_id,
                     "grnUnitPrice": grn_price,
                     "poUnitPrice": po_price, "deviationPct": round(deviation_pct, 2)},
                    ["purchase_manager"]))

        # R3 超收：本次收货量超过 PO 行「剩余可收量」（收货前快照）。
        # 事件里没有 poRemainingQty 时退回用订量口径，仅作兼容。
        grn_qty = float(line.get("qty") or 0)
        po_qty = float(line.get("poQty") or 0)
        remaining = line.get("poRemainingQty")
        if remaining is not None:
            limit = float(remaining)
            over = grn_qty > limit
            basis = f"PO 行剩余量 {limit:g}"
        else:
            limit = po_qty
            over = po_qty > 0 and grn_qty > po_qty
            basis = f"PO 行订量 {po_qty:g}"
        if over:
            hits.append(RuleHit(
                "R3_QTY_OVER", "warn", aggregate_id,
                f"收货单 {grn_no} 行收货量 {grn_qty:g} 超过 {basis}",
                {"grnNo": grn_no, "materialId": material_id, "grnQty": grn_qty,
                 "poQty": po_qty, "poRemainingQty": remaining},
                ["warehouse_manager"]))
    return hits


def _as_amount(value) -> float:
    """金额字段缺失/None/非数字一律按 0，避免单行脏数据拖垮整个事件。"""
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


# ---- 发票价差 / 三单匹配异常：erp.invoice.received 事件（payload 即可判定，不查库） ----
def rule_invoice(envelope: EventEnvelope) -> list[RuleHit]:
    payload = envelope.payload or {}
    match_status = str(payload.get("matchStatus") or "").upper()
    if match_status not in ("EXCEPTION", "VARIANCE"):
        return []
    invoice_no = str(payload.get("invoiceNo") or envelope.aggregate_id)
    po_no = payload.get("poNo")
    lines = [line for line in (payload.get("lines") or [])
             if isinstance(line, dict)]
    amount_diff = sum(_as_amount(line.get("amountDiff")) for line in lines)
    po_part = f"（采购单 {po_no}）" if po_no else ""
    context = {
        "invoiceNo": invoice_no,
        "poNo": po_no,
        "matchStatus": match_status,
        "amountDiff": round(amount_diff, 2),
        "lineCount": len(lines),
    }
    if match_status == "EXCEPTION":
        return [RuleHit(
            "invoice_exception", INVOICE_EXCEPTION_SEVERITY, invoice_no,
            f"发票 {invoice_no}{po_part}三单匹配异常（EXCEPTION），"
            f"金额差合计 {amount_diff:g}，建议核对开票数量与单价、"
            f"与收货记录及采购订单是否一致，并与供应商确认差异原因",
            context, ["finance"])]
    if abs(amount_diff) < INVOICE_VARIANCE_MIN_DIFF:
        return []
    return [RuleHit(
        "invoice_variance", INVOICE_VARIANCE_SEVERITY, invoice_no,
        f"发票 {invoice_no}{po_part}存在单价差异（VARIANCE），"
        f"金额差合计 {amount_diff:g}，超过 {INVOICE_VARIANCE_MIN_DIFF:g} 元关注线，"
        f"建议逐行核对发票单价与采购单单价，并与供应商确认价差原因",
        context, ["finance"])]


# ---- R4 呆滞 / R5 周转骤降：每日快照事件全量巡检 ----
def rule_slow_moving_and_turnover(envelope: EventEnvelope,
                                  conn: psycopg.Connection) -> list[RuleHit]:
    hits: list[RuleHit] = []
    with conn.cursor() as cur:
        # R4：慢动物料（连续 90 天零出库）且库龄超阈值
        cur.execute(
            "SELECT material_code, material_name, qty_on_hand, inventory_amount, "
            "       days_since_last_out "
            "FROM sem.v_material_slow_moving WHERE days_since_last_out > %s "
            "ORDER BY inventory_amount DESC LIMIT %s",
            (settings.attribution_slow_days, RULE_TOP_N))
        for code, name, qty, amount, age in cur.fetchall():
            hits.append(RuleHit(
                "R4_SLOW_MOVING",
                "warn" if age < SLOW_MOVING_CRITICAL_DAYS else "critical",
                str(code),
                f"物料 {code}（{name}）连续 3 个月零出库，库龄 {age} 天，"
                f"在库数量 {float(qty):g}，占用金额 {float(amount):g}",
                {"materialCode": code, "ageDays": int(age),
                 "amount": float(amount)},
                ["warehouse_manager", "purchase_manager"]))

        # R5：本月出库成本环比降幅 >60% 且库存金额 >5000
        cur.execute(
            "SELECT material_code, material_name, stat_month, outbound_cost FROM ( "
            "  SELECT material_code, material_name, stat_month, outbound_cost, "
            "         LAG(outbound_cost) OVER (PARTITION BY material_code ORDER BY stat_month) "
            "           AS prev_cost "
            "  FROM sem.v_inventory_turnover "
            ") t "
            "WHERE prev_cost IS NOT NULL AND prev_cost > 0 "
            "  AND outbound_cost < prev_cost * %s "
            "ORDER BY stat_month DESC LIMIT %s",
            (R5_DROP_RATIO, RULE_TOP_N))
        for code, name, month, cost in cur.fetchall():
            cur.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM sem.v_inventory_batch "
                "WHERE material_code = %s", (code,))
            stock_amount = float(cur.fetchone()[0])
            if stock_amount > R5_MIN_STOCK_AMOUNT:
                hits.append(RuleHit(
                    "R5_TURNOVER_DROP", "info", str(code),
                    f"物料 {code}（{name}）{month} 出库成本骤降（当月 {float(cost):g}，"
                    f"环比下降超 60%），在库金额 {stock_amount:g}",
                    {"materialCode": code, "month": str(month),
                     "stockAmount": stock_amount},
                    ["warehouse_manager", "purchase_manager"]))
    return hits


class RuleEngine:
    """按事件类型路由到规则；查库失败向上抛，由消费者重投而不是吞成无报告。"""

    def __init__(self, ro_dsn: str | None = None) -> None:
        self._ro_dsn = ro_dsn or settings.ro_dsn

    def evaluate(self, envelope: EventEnvelope) -> list[RuleHit]:
        if envelope.event_type == "erp.grn.posted":
            return rule_price_and_qty(envelope)
        if envelope.event_type == "erp.invoice.received":
            return rule_invoice(envelope)
        handlers = {
            "erp.po.approved": rule_delivery_risk,
            "erp.stock.snapshot": rule_slow_moving_and_turnover,
        }
        handler = handlers.get(envelope.event_type)
        if handler is None:
            return []
        try:
            with psycopg.connect(self._ro_dsn) as conn:
                return handler(envelope, conn)
        except psycopg.Error:
            log.warning("rule query failed for %s, let consumer retry",
                        envelope.event_type, exc_info=True)
            raise
