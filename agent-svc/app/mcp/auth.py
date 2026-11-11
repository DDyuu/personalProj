"""MCP 的 API Key 认证。

MCP 客户端没有 Cookie/Session，用 Authorization: Bearer <api key>，
也接受 X-ERP-Api-Key。中间件负责 401，业务工具只管从 contextvar 取 principal。
"""

from __future__ import annotations

import json

import anyio

from app.mcp.principal import (
    AuthError,
    extract_key,
    reset_current,
    resolve_principal,
    set_current,
)


class PrincipalAuthMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
        api_key = extract_key(headers.get("authorization", ""),
                              headers.get("x-erp-api-key", ""))
        if not api_key:
            await _reject(send, 401, "缺少 API Key")
            return

        try:
            principal = await anyio.to_thread.run_sync(resolve_principal, api_key)
        except AuthError as exc:
            await _reject(send, 401, str(exc))
            return

        token = set_current(principal)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_current(token)


async def _reject(send, status: int, message: str) -> None:
    body = json.dumps({"error": message}, ensure_ascii=False).encode("utf-8")
    await send({
        "type": "http.response.start",
        "status": status,
        "headers": [
            (b"content-type", b"application/json; charset=utf-8"),
            (b"content-length", str(len(body)).encode()),
        ],
    })
    await send({"type": "http.response.body", "body": body})
