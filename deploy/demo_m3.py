"""M3 端到端演示：业务动作 → 事件 → 规则筛 → 归因子图 → 报告。

前置：docker compose up -d 已起 postgres/rabbitmq/erp-admin/agent-svc，
且 17_agent_report.sql / 30_kb.sql 已补跑；主数据（供应商/物料/仓库）
来自既有种子。演示账号按 M1-B RBAC 种子设置 DEMO_USERNAME/DEMO_PASSWORD。

用法（仓库根目录）：
  python deploy/demo_m3.py            # 全链路演示
  python deploy/demo_m3.py --dry-run  # 只做环境检查并打印将执行的步骤
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import uuid

import httpx

ERP = os.getenv("ERP_BASE_URL", "http://127.0.0.1:8080")
TOKEN = os.getenv("ERP_INTERNAL_TOKEN", "local-dev-token")
DEMO_USER = os.getenv("DEMO_USERNAME", "admin")
DEMO_PASS = os.getenv("DEMO_PASSWORD", "admin123")
PG_CONTAINER = os.getenv("PG_CONTAINER", "erp-postgres")
MQ_CONTAINER = os.getenv("MQ_CONTAINER", "erp-rabbitmq")

STAMP = uuid.uuid4().hex[:8]


class DemoError(RuntimeError):
    """演示可预期的环境/接口问题，输出提示而不是堆栈。"""


def container_running(name: str) -> bool:
    try:
        out = subprocess.run(
            ["docker", "inspect", "-f", "{{.State.Running}}", name],
            capture_output=True, text=True)
    except FileNotFoundError:
        raise DemoError("未找到 docker 命令：请确认 Docker Desktop 已启动并在 PATH 中")
    return out.returncode == 0 and out.stdout.strip() == "true"


def psql(sql: str) -> str:
    try:
        out = subprocess.run(
            ["docker", "exec", PG_CONTAINER, "psql", "-U", "erp_admin", "-d", "erp",
             "-tAc", sql],
            capture_output=True, text=True)
    except FileNotFoundError:
        raise DemoError("未找到 docker 命令：请确认 Docker Desktop 已启动")
    if out.returncode != 0:
        raise DemoError(f"psql 执行失败：{out.stderr.strip()[:300]}")
    return out.stdout.strip()


def request(method: str, url: str, **kwargs) -> httpx.Response:
    try:
        resp = httpx.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise DemoError(f"请求 {url} 失败：{exc}") from exc
    if resp.status_code >= 400:
        raise DemoError(f"请求 {url} 返回 HTTP {resp.status_code}：{resp.text[:300]}")
    return resp


def preflight() -> None:
    print(f"检查环境：ERP={ERP} PostgreSQL={PG_CONTAINER} RabbitMQ={MQ_CONTAINER}")
    if not container_running(PG_CONTAINER):
        raise DemoError(f"PostgreSQL 容器 {PG_CONTAINER} 未运行："
                        "先在 deploy 目录执行 docker compose up -d")
    if not container_running(MQ_CONTAINER):
        raise DemoError(f"RabbitMQ 容器 {MQ_CONTAINER} 未运行："
                        "事件不会被消费，先在 deploy 目录执行 docker compose up -d")
    url = f"{ERP}/actuator/health"
    try:
        resp = httpx.get(url, timeout=5)
    except httpx.HTTPError as exc:
        raise DemoError(f"Java 服务不可达（{url}）：先启动 erp-admin"
                        "（deploy 目录 docker compose up -d erp-admin）") from exc
    if resp.status_code != 200:
        raise DemoError(f"Java 服务健康检查失败：HTTP {resp.status_code}"
                        "（erp-admin 可能未启动或未就绪）")
    print("环境检查通过")


def login() -> str:
    resp = request("POST", f"{ERP}/api/auth/login",
                   json={"username": DEMO_USER, "password": DEMO_PASS}, timeout=10)
    data = resp.json()
    token = data.get("token") or data.get("accessToken") or ""
    if not token:
        raise DemoError("登录响应缺少 token：核对 DEMO_USERNAME/DEMO_PASSWORD 与 M1-B 登录接口")
    return token


def seed() -> tuple[str, str]:
    """复用既有主数据，造 DRAFT PO（昨日到期）与 DRAFT GRN（价格 +20%）。"""
    supplier_id = psql("SELECT id FROM erp.md_supplier ORDER BY id LIMIT 1")
    material_id = psql("SELECT id FROM erp.md_material ORDER BY id LIMIT 1")
    warehouse_id = psql("SELECT id FROM erp.md_warehouse ORDER BY id LIMIT 1")
    if not (supplier_id and material_id and warehouse_id):
        raise DemoError("缺少主数据：先执行 deploy/seed/generate.py 或 deploy/initdb 种子脚本")
    po_id = psql(f"""
        WITH p AS (
          INSERT INTO erp.po_order (po_no, supplier_id, order_date, expected_date,
                                    status, total_amount)
          VALUES ('PO-DEMO-{STAMP}', {supplier_id}, CURRENT_DATE - 10,
                  CURRENT_DATE - 1, 'DRAFT', 500)
          RETURNING id)
        INSERT INTO erp.po_line (po_id, line_no, material_id, qty, unit_price, amount)
        SELECT p.id, 1, {material_id}, 50, 10.00, 500 FROM p
        RETURNING po_id""").splitlines()[0].strip()
    po_line_id = psql(f"SELECT id FROM erp.po_line WHERE po_id = {po_id}")
    grn_id = psql(f"""
        WITH g AS (
          INSERT INTO erp.grn_receipt (grn_no, po_id, receipt_date, warehouse_id, status)
          VALUES ('GRN-DEMO-{STAMP}', {po_id}, CURRENT_DATE, {warehouse_id}, 'DRAFT')
          RETURNING id)
        INSERT INTO erp.grn_line (grn_id, po_line_id, material_id, qty, batch_no, unit_price)
        SELECT g.id, {po_line_id}, {material_id}, 50, 'B-{STAMP}', 12.00 FROM g
        RETURNING grn_id""").splitlines()[0].strip()
    return po_id, grn_id


def report_count() -> int:
    return int(psql("SELECT count(*) FROM erp.agent_report"))


def wait_for_reports(before: int, timeout: int) -> int:
    """等待报告数超过 before，返回最新总数；超时返回当前值（不中断演示）。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        current = report_count()
        if current > before:
            return current
        time.sleep(2)
    return report_count()


def print_recent_reports() -> None:
    rows = psql("SELECT id || ' | ' || rule_code || ' | ' || severity || ' | ' || finding "
                "FROM erp.agent_report WHERE created_at > now() - interval '5 minutes' "
                "ORDER BY id")
    print(rows or "（无新报告）")


def dry_run() -> None:
    preflight()
    print("\n[dry-run] 将执行：")
    print("  1) 用既有主数据造 DRAFT PO（昨日到期）与 DRAFT GRN（单价 12 vs 10）")
    print("  2) 登录获取 JWT，POST /api/po/{id}/approve 触发 erp.po.approved → R1")
    print("  3) 等待 R1 报告产出后 POST /api/grn/{id}/post 触发 erp.grn.posted → R2")
    print("  4) POST /internal/stock/snapshot/run 触发 erp.stock.snapshot → R4/R5")
    print("  5) 轮询 erp.agent_report 并打印归因报告")
    print("[dry-run] 未写入任何数据")


def main() -> None:
    global ERP, TOKEN, DEMO_USER, DEMO_PASS
    parser = argparse.ArgumentParser(
        description="M3 端到端演示：造数 → 审批/过账/快照 → 归因报告")
    parser.add_argument("--erp-base-url", default=ERP)
    parser.add_argument("--token", default=TOKEN, help="内部接口 token（默认 ERP_INTERNAL_TOKEN）")
    parser.add_argument("--username", default=DEMO_USER)
    parser.add_argument("--password", default=DEMO_PASS)
    parser.add_argument("--wait", type=int, default=120, help="等待报告的秒数")
    parser.add_argument("--dry-run", action="store_true",
                        help="只做环境检查并打印将执行的步骤")
    args = parser.parse_args()

    ERP, TOKEN, DEMO_USER, DEMO_PASS = (args.erp_base_url, args.token,
                                        args.username, args.password)

    print("== M3 异常巡检归因演示 ==")
    if args.dry_run:
        dry_run()
        return

    preflight()
    po_id, grn_id = seed()
    print(f"造数完成: PO {po_id}（昨日到期未收齐 → R1）/ GRN {grn_id}（价格偏差 20% → R2）")

    token = login()
    headers = {"Authorization": f"Bearer {token}"}
    before = report_count()

    request("POST", f"{ERP}/api/po/{po_id}/approve", headers=headers, timeout=10)
    print("PO 审批完成 → erp.po.approved 已发布")
    # R1 读的是「当前未收数量」，先等 R1 产出再过账，避免 GRN 回填把未交数量清零
    count = wait_for_reports(before, min(args.wait, 60))
    if count > before:
        print(f"R1 报告已产出（累计 {count} 条）")
    else:
        print("[warn] 未在超时内看到 R1 报告：检查 erp-admin 是否发布事件、"
              "agent-svc 消费者是否在线（FakeLLM 也会产出兜底报告）")

    request("POST", f"{ERP}/api/grn/{grn_id}/post", headers=headers, timeout=10)
    print("GRN 过账完成 → erp.grn.posted 已发布")

    request("POST", f"{ERP}/internal/stock/snapshot/run",
            headers={"X-ERP-Internal-Token": TOKEN}, timeout=30)
    print("库存快照触发 → erp.stock.snapshot 已发布")

    print("等待归因消费者产出报告 ...")
    wait_for_reports(count, args.wait)

    print("\n== 归因报告（R4/R5 取决于库存巡检数据，无数据则本轮不命中）==")
    print_recent_reports()
    print("\n后续：MCP 资源 erp://report/attribution/{id} 可读报告；"
          "kb.attribution_case 已沉淀为历史案例供下次召回。")


if __name__ == "__main__":
    try:
        main()
    except DemoError as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
