"""M6 端到端演示：应付暂估 → 发票三单匹配（数量/单价）→ 暂估结算。

前置：docker compose 已起 erp-postgres / rabbitmq，Java 服务在 127.0.0.1:8080，
库里至少有一张 APPROVED/CLOSED 且「已收货数量 > 已开票数量」的采购订单行。

流程：
1. 生成当月暂估（已收未开）
2. 登记正常发票（单价一致）→ MATCHED，并结算该 PO 行暂估
3. 登记价差发票（单价 +6%）→ VARIANCE
4. 再次生成暂估（幂等，已结算行不重复生成）
5. 查询暂估列表与合计、发票列表状态

说明：脚本会消耗演示采购行的未开票数量。若提示没有可演示的采购行，
清空演示应付数据后重跑：
  docker exec erp-postgres psql -U erp_admin -d erp -c \
    "DELETE FROM erp.ap_accrual; DELETE FROM erp.ap_match; \
     DELETE FROM erp.ap_invoice_line; DELETE FROM erp.ap_invoice;"
"""

from __future__ import annotations

import json
import secrets
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

ERP_BASE_URL = "http://127.0.0.1:8080"
DEMO_USERNAME = "admin"
DEMO_PASSWORD = "admin123"
PG_CONTAINER = "erp-postgres"


def psql(sql: str) -> str:
    result = subprocess.run(
        ["docker", "exec", PG_CONTAINER, "psql", "-U", "erp_admin", "-d", "erp", "-tAc", sql],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def request(method: str, path: str, token: str | None = None, body: dict | None = None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(f"{ERP_BASE_URL}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"message": raw}


def login() -> str:
    status, data = request("POST", "/api/auth/login",
                           body={"username": DEMO_USERNAME, "password": DEMO_PASSWORD})
    if status != 200:
        sys.exit(f"登录失败：{status} {data}")
    return data["token"]


def fetch_candidates(limit: int) -> list[dict]:
    rows = psql(
        "SELECT po.po_no || '|' || po.id || '|' || po.supplier_id || '|' || pl.id || '|'"
        " || pl.material_id || '|' || m.code || '|' || m.name || '|' || pl.received_qty"
        " || '|' || pl.unit_price || '|' || (pl.received_qty - COALESCE(("
        "   SELECT sum(il.qty) FROM erp.ap_invoice_line il WHERE il.po_line_id = pl.id), 0)) "
        "FROM erp.po_order po "
        "JOIN erp.po_line pl ON pl.po_id = po.id "
        "JOIN erp.md_material m ON m.id = pl.material_id "
        "WHERE po.status IN ('APPROVED','CLOSED') AND pl.received_qty > 0 "
        "AND pl.received_qty > COALESCE((SELECT sum(il.qty) FROM erp.ap_invoice_line il "
        "  WHERE il.po_line_id = pl.id), 0) "
        f"ORDER BY po.id DESC, pl.id LIMIT {limit};"
    )
    candidates = []
    for row in rows.splitlines():
        (po_no, po_id, supplier_id, po_line_id, material_id, code, name,
         received, price, open_qty) = row.split("|")
        candidates.append({
            "poNo": po_no, "poId": int(po_id), "supplierId": int(supplier_id),
            "poLineId": int(po_line_id), "materialId": int(material_id),
            "materialCode": code, "materialName": name,
            "receivedQty": Decimal(received), "unitPrice": Decimal(price),
            "openQty": Decimal(open_qty),
        })
    return candidates


def money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def register(token: str, invoice_no: str, po: dict, qty: Decimal,
             price: Decimal) -> tuple[int, dict]:
    amount = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    tax = (amount * Decimal("0.13")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    body = {
        "invoiceNo": invoice_no,
        "supplierId": po["supplierId"],
        "poId": po["poId"],
        "invoiceDate": date.today().isoformat(),
        "amountExclTax": money(amount),
        "taxAmount": money(tax),
        "lines": [{
            "poLineId": po["poLineId"],
            "materialId": po["materialId"],
            "qty": float(qty),
            "unitPrice": money(price),
        }],
    }
    return request("POST", "/api/ap/invoices", token, body)


def generate_accruals(token: str, period: str) -> dict:
    status, data = request("POST", "/api/ap/accruals/generate", token, {"period": period})
    if status != 200:
        sys.exit(f"生成暂估失败：{status} {data}")
    return data


def describe(candidate: dict) -> str:
    return (f"po={candidate['poNo']} line={candidate['poLineId']} "
            f"material={candidate['materialCode']} "
            f"已收={candidate['receivedQty']} 未开={candidate['openQty']} "
            f"单价={candidate['unitPrice']}")


def main() -> int:
    token = login()
    period = date.today().strftime("%Y-%m")
    stamp = datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(2)

    candidates = fetch_candidates(2)
    if not candidates:
        sys.exit("没有可演示的采购行（需已审批/已关闭、已收货且仍有未开票数量）；"
                 "请按脚本头部说明清空演示应付数据后重跑")

    first = candidates[0]
    print(f"采购行：{describe(first)}")

    print("== 1. 生成当月暂估 ==")
    before = generate_accruals(token, period)
    print(json.dumps(before, ensure_ascii=False))

    if len(candidates) >= 2:
        second = candidates[1]
        qty_a = first["openQty"]
        qty_b = second["openQty"]
    else:
        second = first
        qty_a = (first["openQty"] / 2).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        qty_b = first["openQty"] - qty_a
    print(f"采购行B：{describe(second)} 本次开票={qty_b}")

    print("== 2. 登记正常发票（单价一致，应 MATCHED） ==")
    status, matched = register(token, f"INV-M6-{stamp}-A", first, qty_a, first["unitPrice"])
    head = matched.get("head", {}) if isinstance(matched, dict) else {}
    print(f"register -> {status} status={head.get('status')} "
          f"matched={head.get('matchedCount')} variance={head.get('varianceCount')} "
          f"exception={head.get('exceptionCount')}")
    if status != 200 or head.get("status") != "MATCHED":
        print(json.dumps(matched, ensure_ascii=False))
        return 1

    variance_price = (second["unitPrice"] * Decimal("1.06")).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP)
    print("== 3. 登记价差发票（单价 +6%，应 VARIANCE） ==")
    status, variance = register(token, f"INV-M6-{stamp}-B", second, qty_b, variance_price)
    head = variance.get("head", {}) if isinstance(variance, dict) else {}
    lines = variance.get("lines", [])
    print(f"register -> {status} status={head.get('status')} "
          f"lines={[(l.get('matchStatus'), l.get('priceDiffPct'), l.get('amountDiff')) for l in lines]}")
    if status != 200 or head.get("status") != "VARIANCE":
        print(json.dumps(variance, ensure_ascii=False))
        return 1

    print("== 4. 再次生成暂估（幂等，已结算行不重复生成） ==")
    after = generate_accruals(token, period)
    print(json.dumps(after, ensure_ascii=False))

    print("== 5. 暂估与发票列表 ==")
    status, accruals = request("GET", f"/api/ap/accruals?period={period}", token)
    rows = accruals if isinstance(accruals, list) else []
    open_total = sum((Decimal(str(row.get("amount") or 0))
                      for row in rows if row.get("status") == "OPEN"), Decimal("0"))
    settled = sum(1 for row in rows if row.get("status") == "SETTLED")
    print(f"accruals -> {status} 条数={len(rows)} 已结算={settled} OPEN合计={open_total}")

    status, invoices = request("GET", "/api/ap/invoices?status=VARIANCE&limit=5", token)
    print(f"variance invoices -> {status} "
          f"{[(row.get('invoiceNo'), row.get('status')) for row in invoices]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
