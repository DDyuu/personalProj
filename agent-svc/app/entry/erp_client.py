"""调用 Java 内部接口。Python 不直接写 erp 业务表。"""

from __future__ import annotations

import httpx


class ErpInternalClient:
    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url.rstrip("/")
        self._token = token

    def create_action(self, run_id: str, payload: dict) -> int:
        response = httpx.post(
            f"{self._base_url}/internal/agent/actions",
            headers={"X-ERP-Internal-Token": self._token},
            json={"runId": run_id, "actionType": "create_receipt_draft", "payload": payload},
            timeout=10,
        )
        response.raise_for_status()
        return int(response.json()["id"])

    def get_action(self, action_id: int) -> dict:
        response = httpx.get(
            f"{self._base_url}/internal/agent/actions/{action_id}",
            headers={"X-ERP-Internal-Token": self._token},
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
