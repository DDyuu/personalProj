"""LLM 客户端。走 OpenAI 兼容协议，换模型只改配置。

未配置密钥时回落到 FakeLLM，保证测试与评测在没有 API Key 的环境下也能跑通。
"""

from __future__ import annotations

import httpx


def strip_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


class FakeLLM:
    def __init__(self, replies: list[str] | None = None) -> None:
        self._replies = [strip_fence(r) for r in (replies or ["SELECT 1"])]
        self._index = 0
        self.calls: list[str] = []

    def complete(self, prompt: str) -> str:
        self.calls.append(prompt)
        if self._index < len(self._replies):
            reply = self._replies[self._index]
            self._index += 1
            return reply
        return self._replies[-1]


class OpenAICompatibleLLM:
    def __init__(self, base_url: str, api_key: str, model: str, timeout_seconds: int) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds

    def complete(self, prompt: str) -> str:
        response = httpx.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={
                "model": self._model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
            },
            timeout=self._timeout,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        return strip_fence(content)


def build_llm(base_url: str, api_key: str, model: str, timeout_seconds: int):
    if not base_url or not api_key:
        return FakeLLM()
    return OpenAICompatibleLLM(base_url, api_key, model, timeout_seconds)
