"""知识库 MCP Client。归因子图经它调用 kb MCP Server 的工具。

每次调用写入 agent_tool_call 审计（tool_name = kb.<tool>），
保证「Agent 是怎么知道的」全程可追溯。
"""

from __future__ import annotations

import json
import time

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.audit.client import AuditClient


class KbClient:
    def __init__(self, base_url: str, internal_token: str,
                 audit: AuditClient | None, user_id: int = 0,
                 mode: str = "scheduled") -> None:
        self._url = base_url.rstrip("/") + "/kb/mcp"
        self._token = internal_token
        self._audit = audit
        self._user_id = user_id
        self._mode = mode

    def call(self, run_id: str, tool: str, args: dict, seq: int = 0) -> dict:
        async def _call() -> dict:
            async with streamablehttp_client(
                self._url,
                headers={"X-ERP-Internal-Token": self._token},
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool, args)
                    texts = [c.text for c in result.content if getattr(c, "text", None)]
                    return json.loads(texts[0]) if texts else {}

        start = time.monotonic()
        try:
            data = anyio.run(_call)
            self._record(run_id, tool, args, start, True, seq)
            return data
        except Exception as exc:
            self._record(run_id, tool, args, start, False, seq)
            return {"error": str(exc)}

    def _record(self, run_id: str, tool: str, args: dict,
                start: float, ok: bool, seq: int) -> None:
        if self._audit is None:
            return
        self._audit.tool_call(run_id, self._user_id, seq, f"kb.{tool}", args,
                              int((time.monotonic() - start) * 1000), ok,
                              mode=self._mode)
