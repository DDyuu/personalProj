"""M4 端到端演示：抽取 → 待确认 → 生成 GRN DRAFT → 过账。

前置：docker compose 已起 erp-postgres / rabbitmq，Java 与 agent-svc 都在本机运行，
库里至少有一张 APPROVED 且尚有未收数量的采购订单。
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date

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


def pick_po() -> tuple[str, list[dict]]:
    po_no = psql(
        "SELECT po.po_no FROM erp.po_order po "
        "WHERE po.status = 'APPROVED' AND EXISTS ("
        "  SELECT 1 FROM erp.po_line pl WHERE pl.po_id = po.id AND pl.qty > pl.received_qty"
        ") ORDER BY po.id DESC LIMIT 1;"
    )
    if not po_no:
        sys.exit("没有可演示的已审批采购订单，请先造数")
    rows = psql(
        "SELECT m.code || '|' || m.name || '|' || (pl.qty - pl.received_qty) || '|' || pl.unit_price "
        "FROM erp.po_line pl JOIN erp.md_material m ON m.id = pl.material_id "
        f"WHERE pl.po_id = (SELECT id FROM erp.po_order WHERE po_no = '{po_no}') "
        "ORDER BY pl.id LIMIT 2;"
    )
    lines = []
    for row in rows.splitlines():
        code, name, remaining, price = row.split("|")
        lines.append({"code": code, "name": name,
                      "qty": min(float(remaining), 10.0), "price": price})
    return po_no, lines


def build_document(po_no: str, lines: list[dict], qty_scale: float = 1.0) -> str:
    warehouse = psql("SELECT code FROM erp.md_warehouse ORDER BY id LIMIT 1;") or "WH-MAIN"
    head = (f"送货单\n采购单号: {po_no}\n收货日期: {date.today().isoformat()}\n"
            f"仓库: {warehouse}\n")
    body = "\n".join(
        f"{index}. {line['name']} 数量 {line['qty'] * qty_scale:g} "
        f"单价 {line['price']} 批次 DEMO-{date.today().strftime('%m%d')}"
        for index, line in enumerate(lines, start=1)
    )
    return f"{head}\n{body}\n"


def extract(token: str, doc: str) -> dict:
    status, data = request("POST", "/api/agent/entry/extract", token, {
        "fileName": "demo.txt",
        "contentType": "text/plain",
        "contentBase64": base64.b64encode(doc.encode("utf-8")).decode("ascii"),
    })
    if status != 200:
        sys.exit(f"抽取失败：{status} {data}")
    return data


def approve(token: str, action_id: int, draft: dict) -> dict:
    body = {
        "receiptDate": draft["receiptDate"],
        "warehouseId": draft["warehouseId"],
        "lines": [{
            "poLineId": line["poLineId"], "materialId": line["materialId"],
            "materialCode": line["materialCode"], "qty": line["qty"],
            "unitPrice": line["unitPrice"], "batchNo": line["batchNo"],
        } for line in draft["lines"]],
    }
    return request("POST", f"/api/agent/entry/actions/{action_id}/approve", token, body)


def main() -> int:
    token = login()
    po_no, lines = pick_po()

    print("== 1. 正常单据 ==")
    normal = extract(token, build_document(po_no, lines))
    draft = normal["draft"]
    print(f"action={normal['actionId']} po={draft['poNo']} blockers={draft['blockers']}")
    if draft["blockers"]:
        sys.exit(f"正常样本不应有阻断项：{draft}")

    status, grn = approve(token, normal["actionId"], draft)
    print(f"approve -> {status} {grn}")
    if status != 200:
        return 1

    status, posted = request("POST", f"/api/grn/{grn['grnId']}/post", token)
    print(f"post -> {status} {posted}")
    if status != 200:
        return 1

    print("== 2. 超收单据（应被阻断） ==")
    over = extract(token, build_document(po_no, lines, qty_scale=1000))
    over_draft = over["draft"]
    print(f"blockers={over_draft['blockers']} lines={[(l['level'], l['qty']) for l in over_draft['lines']]}")
    status, rejected = approve(token, over["actionId"], over_draft)
    print(f"approve -> {status} {rejected}")
    if status < 400:
        return 1

    print("== 3. 驳回 ==")
    status, data = request("POST", f"/api/agent/entry/actions/{over['actionId']}/reject",
                           token, {"reason": "演示驳回"})
    print(f"reject -> {status} {data}")

    print("== 4. 重复确认（应 409） ==")
    status, data = approve(token, normal["actionId"], draft)
    print(f"approve again -> {status} {data}")
    if status != 409:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
