"""把项目现有的 OpenAI 兼容网关包装成 LangChain ChatModel。

不引入 langchain-openai：一是避免 Python 3.14 上额外的二进制依赖，
二是保持"一个模型网关"——鉴权、地址、超时仍然只有一处配置。
"""

from __future__ import annotations

import json
from typing import Any, Iterator

import httpx
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (AIMessage, AIMessageChunk, BaseMessage,
                                     HumanMessage, SystemMessage, ToolMessage)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import Field

from app.config import settings


def _text(content: Any) -> str:
    """content 可能是字符串，也可能是 block 列表，统一取文本部分。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                value = block.get("text") or block.get("content")
                if isinstance(value, str):
                    parts.append(value)
        return "".join(parts)
    return str(content)


def _to_openai(message: BaseMessage) -> dict[str, Any]:
    if isinstance(message, SystemMessage):
        return {"role": "system", "content": _text(message.content)}
    if isinstance(message, HumanMessage):
        return {"role": "user", "content": _text(message.content)}
    if isinstance(message, ToolMessage):
        return {"role": "tool", "content": _text(message.content),
                "tool_call_id": message.tool_call_id}
    if isinstance(message, AIMessage):
        payload: dict[str, Any] = {"role": "assistant",
                                   "content": _text(message.content)}
        if message.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.get("id") or f"call_{index}",
                    "type": "function",
                    "function": {
                        "name": call.get("name", ""),
                        "arguments": json.dumps(call.get("args") or {},
                                                ensure_ascii=False),
                    },
                }
                for index, call in enumerate(message.tool_calls)
            ]
        return payload
    return {"role": "user", "content": _text(message.content)}


class OpenAICompatibleChatModel(BaseChatModel):
    base_url: str
    api_key: str
    model: str
    timeout_seconds: int = 60
    temperature: float = 0.0
    tools: list[dict[str, Any]] = Field(default_factory=list)
    tool_choice: str | None = None

    @property
    def _llm_type(self) -> str:
        return "openai-compatible"

    def bind_tools(self, tools, *, tool_choice: str | None = None, **kwargs):
        converted = [convert_to_openai_tool(tool) for tool in tools]
        return self.model_copy(update={
            "tools": converted,
            "tool_choice": tool_choice or self.tool_choice,
        })

    def _payload(self, messages: list[BaseMessage],
                 stop: list[str] | None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_openai(message) for message in messages],
            "temperature": self.temperature,
        }
        if self.tools:
            payload["tools"] = self.tools
            if self.tool_choice:
                payload["tool_choice"] = self.tool_choice
        if stop:
            payload["stop"] = stop
        return payload

    def _generate(self, messages: list[BaseMessage],
                  stop: list[str] | None = None,
                  run_manager: CallbackManagerForLLMRun | None = None,
                  **kwargs: Any) -> ChatResult:
        payload = self._payload(messages, stop)
        response = httpx.post(
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
            timeout=self.timeout_seconds,
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]

        tool_calls: list[dict[str, Any]] = []
        for index, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            raw_args = function.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except json.JSONDecodeError:
                args = {"_raw": raw_args}
            tool_calls.append({
                "name": function.get("name", ""),
                "args": args,
                "id": call.get("id") or f"call_{index}",
                "type": "tool_call",
            })

        reply = AIMessage(content=_text(message.get("content")),
                          tool_calls=tool_calls)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(self, messages: list[BaseMessage],
                stop: list[str] | None = None,
                run_manager: CallbackManagerForLLMRun | None = None,
                **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        """按 OpenAI SSE 协议流式输出，同时兼容增量 tool_calls。"""
        payload = self._payload(messages, stop)
        payload["stream"] = True
        with httpx.stream(
            "POST",
            f"{self.base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json=payload,
            timeout=self.timeout_seconds,
        ) as response:
            response.raise_for_status()
            data_lines: list[str] = []
            for line in response.iter_lines():
                if line == "":
                    if not data_lines:
                        continue
                    data = "\n".join(data_lines)
                    data_lines = []
                    if data.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    content = _text(delta.get("content"))
                    tool_chunks: list[dict[str, Any]] = []
                    for item in delta.get("tool_calls") or []:
                        function = item.get("function") or {}
                        tool_chunks.append({
                            "name": function.get("name") or "",
                            "args": function.get("arguments") or "",
                            "id": item.get("id") or "",
                            "index": item.get("index", 0),
                            "type": "tool_call_chunk",
                        })
                    if not content and not tool_chunks:
                        continue
                    if run_manager and content:
                        run_manager.on_llm_new_token(content)
                    yield ChatGenerationChunk(message=AIMessageChunk(
                        content=content, tool_call_chunks=tool_chunks))
                    continue
                if line.startswith("data:"):
                    data_lines.append(line[5:].strip())


def build_chat_model() -> OpenAICompatibleChatModel | None:
    """未配置模型时返回 None，由接口显式返回 503，不用假模型冒充回答。"""
    if not settings.llm_base_url or not settings.llm_api_key:
        return None
    return OpenAICompatibleChatModel(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )
