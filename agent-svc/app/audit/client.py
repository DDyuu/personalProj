"""审计上报。Python 侧不持有业务库写权限，审计统一经 Java 内部接口落库。

base_url 为空时只收集不发送，便于本地与测试环境。
"""

from __future__ import annotations

import httpx


class AuditClient:
    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token
        self.pending: list[dict] = []

    def start_run(self, run_id: str, user_id: int, mode: str = "interactive") -> None:
        self._post("/internal/agent/runs",
                   {"runId": run_id, "userId": user_id, "mode": mode})

    def finish_run(self, run_id: str, status: str = "success") -> None:
        self._post("/internal/agent/runs/finish",
                   {"runId": run_id, "status": status})

    def tool_call(self, run_id: str, user_id: int, seq: int, tool_name: str,
                  args: dict, duration_ms: int, ok: bool,
                  mode: str = "interactive") -> None:
        self._post("/internal/agent/tool-calls", {
            "runId": run_id,
            "userId": user_id,
            "mode": mode,
            "seq": seq,
            "toolName": tool_name,
            "args": args,
            "durationMs": duration_ms,
            "ok": ok,
        })

    def _post(self, path: str, payload: dict) -> None:
        self.pending.append({"path": path, "payload": payload})
        if not self._base_url:
            return
        httpx.post(
            f"{self._base_url}{path}",
            headers={"X-ERP-Internal-Token": self._token},
            json=payload,
            timeout=5,
        )
