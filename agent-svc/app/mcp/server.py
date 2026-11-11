"""MCP Server 装配。

把 app.mcp.tools / app.mcp.resources 注册到 FastMCP，
并以 stateless Streamable HTTP 方式挂到 FastAPI 的 /mcp。
认证走 PrincipalAuthMiddleware，业务实现不感知传输层。
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp import resources as resource_impl
from app.mcp import tools as tool_impl
from app.mcp.auth import PrincipalAuthMiddleware

# 服务由内网网关/Java 侧调用，Host 不固定；且每个请求都由 API Key 认证，
# 这里关闭 FastMCP 针对 localhost 自动开启的 Host 白名单，避免反向代理下 421。
mcp = FastMCP(
    "erp-mcp",
    stateless_http=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@mcp.tool()
def query_semantic(view: str, filters: list[dict] | None = None,
                   columns: list[str] | None = None, order_by: str | None = None,
                   limit: int = 100) -> dict:
    """按语义视图查询业务数据（只读）。

    Args:
        view: 语义视图名，例如 v_purchase_order。
        filters: 过滤条件列表，每项的 column/op/value 对应列名、操作符、取值。
        columns: 需要返回的列名；为空时返回视图默认列。
        order_by: 排序列名。
        limit: 返回行数上限，受服务端最大行数约束。
    """
    return tool_impl.query_semantic(view, filters, columns, order_by, limit)


@mcp.tool()
def get_purchase_order(po_no: str) -> dict:
    """按采购单号查询采购订单（只读）。

    Args:
        po_no: 采购单号。
    """
    return tool_impl.get_purchase_order(po_no)


@mcp.tool()
def get_inventory_batches(material_code: str) -> dict:
    """按物料编码查询在库批次，按库龄倒序（只读）。

    Args:
        material_code: 物料编码。
    """
    return tool_impl.get_inventory_batches(material_code)


@mcp.tool()
def get_ap_invoice(invoice_no: str) -> dict:
    """按发票号查询应付发票及匹配状态（只读）。

    Args:
        invoice_no: 发票号。
    """
    return tool_impl.get_ap_invoice(invoice_no)


@mcp.tool()
def list_ap_accruals(period: str, status: str | None = None) -> dict:
    """按期间查询应付暂估（只读）。

    Args:
        period: 会计期间，格式 YYYY-MM。
        status: 暂估状态，例如 OPEN、SETTLED；为空时返回该期间全部暂估。
    """
    return tool_impl.list_ap_accruals(period, status)


@mcp.tool()
def create_receipt_draft(po_no: str, receipt_date: str | None = None,
                         lines: list[dict] | None = None, note: str | None = None) -> dict:
    """生成收货草稿（DRAFT）。只创建待确认动作，业务数据由 ERP 审批后写入。

    Args:
        po_no: 采购单号。
        receipt_date: 收货日期，格式 YYYY-MM-DD。
        lines: 收货行，每项包含物料编码与数量。
        note: 备注。
    """
    return tool_impl.create_receipt_draft(po_no, receipt_date, lines, note)


@mcp.tool()
def extract_receipt_document(file_name: str, content_type: str,
                             content_b64: str) -> dict:
    """从送货单文档抽取收货草稿（DRAFT），返回待确认动作。

    Args:
        file_name: 文件名，用于判断文本 / PDF / 图片。
        content_type: MIME 类型，例如 text/plain、application/pdf、image/png。
        content_b64: 文件内容的 Base64 编码。
    """
    return tool_impl.extract_receipt_document(file_name, content_type, content_b64)


@mcp.tool()
def track_business(intent: str, target_ref: str | None = None) -> dict:
    """业务对象追踪（TRACE，只读）。启动 LangGraph 子图进行多步业务追踪，返回完整追踪报告。

    Args:
        intent: 用户原始意图，如 "PO-2024-0157 卡在哪了"。
        target_ref: 可选的显式业务对象标识，如 "PO-2024-0157"。
    """
    return tool_impl.track_business(intent, target_ref)


@mcp.resource("erp://catalog/tables")
def catalog_tables() -> dict:
    """语义目录中的表、列说明，已剔除敏感列。"""
    return resource_impl.catalog_tables()


@mcp.resource("erp://catalog/metrics")
def catalog_metrics() -> dict:
    """语义目录中的指标及其口径定义。"""
    return resource_impl.catalog_metrics()


@mcp.resource("erp://report/attribution/{report_id}")
def attribution_report(report_id: str) -> dict:
    """异常归因报告；当前版本由 M3 提供。"""
    return resource_impl.attribution_report(report_id)


@mcp.resource("erp://draft/receipt/{action_id}")
def receipt_draft(action_id: str) -> dict:
    """待确认收货草稿；approved 后包含 result.grnId / grnNo。"""
    return resource_impl.receipt_draft(action_id)


@mcp.resource("erp://ap/invoice/{invoice_no}")
def ap_invoice(invoice_no: str) -> dict:
    """应付发票上下文；发票不存在时 available 为 false。"""
    return resource_impl.ap_invoice(invoice_no)


@mcp.resource("erp://audit/runs")
def audit_runs() -> list[dict]:
    """当前调用者最近的 MCP 运行记录。"""
    return resource_impl.audit_runs()


@mcp.resource("erp://contract/tools")
def contract_tools() -> dict:
    """工具风险分级与资源清单契约。"""
    return resource_impl.contract_tools()


class _MountRootPath:
    """把裸挂载根路径归一化为子应用根路径。

    Starlette 的 Mount 只匹配 /mcp/...，裸 /mcp 会被顶层 307 重定向，
    认证会落到重定向之后；这里让 /mcp 直接进入 MCP 子应用。
    kb MCP 挂在 /kb/mcp 上，复用同一处理。
    """

    def __init__(self, app, mount_path: str = "/mcp") -> None:
        self.app = app
        self._mount_path = mount_path

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http" and scope.get("path") == self._mount_path:
            scope = dict(scope, path=f"{self._mount_path}/",
                         root_path=self._mount_path)
        await self.app(scope, receive, send)


def build_asgi():
    """返回带 API Key 认证的 MCP ASGI 子应用，供 FastAPI 挂载。"""
    return _MountRootPath(PrincipalAuthMiddleware(mcp.streamable_http_app()))


@asynccontextmanager
async def mcp_lifespan(app):
    """FastAPI 启动时拉起 Streamable HTTP 会话管理器。

    Mount 不会执行子应用的 lifespan，因此必须在外层显式运行；
    stateless 模式下同样依赖该 task group 处理请求。
    """
    async with mcp.session_manager.run():
        yield
