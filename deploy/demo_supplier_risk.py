"""供应商风险复核端到端演示。

前置：docker compose 已起 erp-postgres / rabbitmq，本机 Java 在 127.0.0.1:8080，
agent-svc 在 8000（DeepSeek 或 FakeLLM 均可），演示数据已生成。

流程：
1. 拉取供应商风险列表（按风险分倒序），取风险最高的一家
2. 手动复核一次，打印报告
3. 再复核一次，验证同日同周期幂等（reused=true）
4. 登记一张价差 +8% 的发票，触发 erp.invoice.received 事件
5. 轮询风险报告，验证事件自动复核已落库

用法：
  python deploy/demo_supplier_risk.py
  python deploy/demo_supplier_risk.py --skip-event   # 只跑手动复核
"""

from __future__ import annotations

import argparse
import json
import secrets
import subprocess
import sys
import time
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


def fetch_candidate() -> dict | None:
    """找一条已审批/已收货且仍有未开票数量的采购行。"""
    rows = psql(
        "SELECT po.po_no || '|' || po.id || '|' || po.supplier_id || '|' || pl.id || '|'"
        " || pl.material_id || '|' || m.code || '|' || pl.unit_price || '|'"
        " || (pl.received_qty - COALESCE((SELECT sum(il.qty) FROM erp.ap_invoice_line il"
        "   WHERE il.po_line_id = pl.id), 0)) "
        "FROM erp.po_order po "
        "JOIN erp.po_line pl ON pl.po_id = po.id "
        "JOIN erp.md_material m ON m.id = pl.material_id "
        "WHERE po.status IN ('APPROVED','CLOSED') AND pl.received_qty > 0 "
        "AND pl.received_qty > COALESCE((SELECT sum(il.qty) FROM erp.ap_invoice_line il "
        "  WHERE il.po_line_id = pl.id), 0) "
        "ORDER BY po.id DESC, pl.id LIMIT 1;"
    )
    if not rows:
        return None
    po_no, po_id, supplier_id, po_line_id, material_id, code, price, open_qty = \
        rows.split("|")
    return {
        "poNo": po_no, "poId": int(po_id), "supplierId": int(supplier_id),
        "poLineId": int(po_line_id), "materialId": int(material_id),
        "materialCode": code, "unitPrice": Decimal(price),
        "openQty": Decimal(open_qty),
    }


def money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def register_variance_invoice(token: str, candidate: dict) -> tuple[int, dict, str]:
    stamp = datetime.now().strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(2)
    invoice_no = f"INV-SR-{stamp}"
    qty = candidate["openQty"]
    price = (candidate["unitPrice"] * Decimal("1.08")).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP)
    amount = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    tax = (amount * Decimal("0.13")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    body = {
        "invoiceNo": invoice_no,
        "supplierId": candidate["supplierId"],
        "poId": candidate["poId"],
        "invoiceDate": date.today().isoformat(),
        "amountExclTax": money(amount),
        "taxAmount": money(tax),
        "lines": [{
            "poLineId": candidate["poLineId"],
            "materialId": candidate["materialId"],
            "qty": float(qty),
            "unitPrice": money(price),
        }],
    }
    status, data = request("POST", "/api/ap/invoices", token, body)
    return status, data, invoice_no


def supplier_code_by_po(po_id: int) -> str:
    return psql(
        "SELECT s.code FROM erp.po_order o JOIN erp.md_supplier s "
        f"ON s.id = o.supplier_id WHERE o.id = {po_id};")


def wait_for_event_report(token: str, supplier_code: str,
                          manual_event_id: str | None, timeout: int = 90) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status, data = request("GET", "/api/agent/supplier-risk/reports?limit=30", token)
        if status == 200:
            for report in data.get("reports") or []:
                if (report.get("aggregateId") == supplier_code
                        and report.get("eventId") != manual_event_id):
                    return report
        time.sleep(3)
    return None


def print_report(report: dict) -> None:
    print(f"  runId     : {report.get('runId')}")
    print(f"  eventId   : {report.get('eventId')}")
    print(f"  severity  : {report.get('severity')}")
    print(f"  finding   : {report.get('finding')}")
    print(f"  action    : {report.get('suggestedAction')}")
    print(f"  evidence  : {len(report.get('evidence') or [])} 条")
    print(f"  roles     : {report.get('visibleToRoles')}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-event", action="store_true", help="跳过事件自动触发")
    parser.add_argument("--days", type=int, default=180)
    args = parser.parse_args()

    token = login()

    print("== 1. 供应商风险列表 ==")
    status, data = request(
        "GET", f"/api/agent/supplier-risk/suppliers?days={args.days}&limit=10", token)
    if status != 200:
        sys.exit(f"查询供应商失败：{status} {data}")
    suppliers = data.get("suppliers") or []
    if not suppliers:
        sys.exit("没有可复核的供应商，请先运行 deploy/seed/generate.py 生成演示数据")
    for item in suppliers[:5]:
        print(f"  {item['supplierCode']:10} {item['supplierName']:12} "
              f"score={item['riskScore']:3} level={item['riskLevel']:8} "
              f"reasons={len(item['riskReasons'])}")
    target = suppliers[0]
    print(f"选中：{target['supplierCode']} {target['supplierName']}")

    print("== 2. 手动复核 ==")
    status, data = request("POST", "/api/agent/supplier-risk/review", token, {
        "supplierCode": target["supplierCode"], "periodDays": args.days})
    if status != 200:
        sys.exit(f"复核失败：{status} {data}")
    manual_report = data.get("report") or {}
    print(f"  reused={data.get('reused')}")
    print_report(manual_report)

    print("== 3. 同日同周期再次复核（应幂等复用） ==")
    status, again = request("POST", "/api/agent/supplier-risk/review", token, {
        "supplierCode": target["supplierCode"], "periodDays": args.days})
    if status != 200:
        sys.exit(f"二次复核失败：{status} {again}")
    print(f"  reused={again.get('reused')} "
          f"eventId={((again.get('report') or {}).get('eventId'))}")
    if again.get("reused") is not True:
        print("  [warn] 预期二次复核复用已有报告，请检查幂等键逻辑")

    if args.skip_event:
        print("已跳过事件自动触发")
        return 0

    print("== 4. 登记价差 +8% 发票，触发自动复核 ==")
    candidate = fetch_candidate()
    if candidate is None:
        print("[warn] 没有可开票的采购行，跳过事件触发")
        return 0
    print(f"  采购行：po={candidate['poNo']} line={candidate['poLineId']} "
          f"qty={candidate['openQty']} price={candidate['unitPrice']}")
    status, invoice, invoice_no = register_variance_invoice(token, candidate)
    head = invoice.get("head", {}) if isinstance(invoice, dict) else {}
    print(f"  register -> {status} status={head.get('status')} invoice={invoice_no}")
    if status != 200 or head.get("status") not in ("VARIANCE", "EXCEPTION"):
        print(json.dumps(invoice, ensure_ascii=False))
        return 1

    supplier_code = supplier_code_by_po(candidate["poId"])
    print(f"等待 {supplier_code} 的事件自动复核报告（最多 90s）...")
    event_report = wait_for_event_report(
        token, supplier_code, manual_report.get("eventId"))
    if event_report is None:
        print("[warn] 未在超时内看到自动复核报告："
              "请检查 RabbitMQ、agent-svc 事件消费者与 LLM 配置")
        return 0

    print("== 5. 事件自动复核报告 ==")
    print_report(event_report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
