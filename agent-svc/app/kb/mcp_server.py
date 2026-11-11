"""制度知识库 MCP Server。

只暴露两个只读检索工具。归因子图经 MCP Client 调用本服务，
使归因的 suggested_action 引用制度条款原文而非模型编造。
"""

from __future__ import annotations

from fastapi.responses import JSONResponse
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import settings
from app.mcp.server import _MountRootPath

kb_mcp = FastMCP(
    "erp-kb-mcp",
    stateless_http=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


@kb_mcp.tool()
def search_policy(query: str, top_k: int = 4) -> dict:
    """按主题检索制度条款（混合检索：语义 + 关键词）。

    Args:
        query: 检索主题，例如「收货价格偏差」「呆滞库存报废」。
        top_k: 返回条款数上限。
    """
    from app.kb.bootstrap import knowledge_store
    refs = knowledge_store().search_policy(query, min(max(top_k, 1), 8))
    return {"policies": [
        {"doc_code": r.doc_code, "doc_title": r.doc_title,
         "section": r.section, "content": r.content, "score": round(r.score, 4)}
        for r in refs
    ]}


@kb_mcp.tool()
def search_cases(query: str, top_k: int = 3) -> dict:
    """召回相似的历史归因案例。

    Args:
        query: 当前异常的描述。
        top_k: 返回案例数上限。
    """
    from app.kb.bootstrap import knowledge_store
    refs = knowledge_store().search_cases(query, min(max(top_k, 1), 5))
    return {"cases": [
        {"rule_code": r.rule_code, "finding": r.finding,
         "suggested_action": r.suggested_action, "score": round(r.score, 4)}
        for r in refs
    ]}


class InternalTokenMiddleware:
    """kb 服务仅限内部组件访问：校验内部令牌，无用户级 principal。"""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            token = headers.get("x-erp-internal-token", "")
            if token != settings.erp_internal_token:
                response = JSONResponse({"detail": "invalid internal token"}, status_code=401)
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)


def build_kb_asgi() -> ASGIApp:
    return _MountRootPath(
        InternalTokenMiddleware(kb_mcp.streamable_http_app()), "/kb/mcp")
