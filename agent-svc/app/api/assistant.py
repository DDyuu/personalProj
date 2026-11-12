"""采购助手 HTTP 入口。仅内网可达，鉴权走 X-ERP-Internal-Token。"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.assistant.agent import run_assistant, stream_assistant
from app.assistant.model import build_chat_model
from app.audit.client import AuditClient
from app.config import settings
from app.mcp.principal import Principal

logger = logging.getLogger(__name__)

router = APIRouter()


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AssistantRequest(BaseModel):
    question: str
    history: list[HistoryMessage] = Field(default_factory=list)
    user_id: int = 0
    user_name: str = ""
    dept_ids: list[int] | None = None
    data_scope: str = "dept"
    roles: list[str] = Field(default_factory=list)
    run_id: str | None = None


class AssistantResponse(BaseModel):
    run_id: str
    answer: str
    citations: list[dict]
    tool_calls: list[dict]
    status: str
    error: str | None


def _run_id(value: str | None) -> str:
    if not value:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="run_id 必须是合法 UUID") from exc


def _history(request: AssistantRequest) -> list[dict]:
    turns = settings.assistant_history_turns
    total = 0
    kept: list[dict] = []
    for item in list(request.history)[-(turns * 2):]:
        content = item.content[:1000]
        if total + len(content) > settings.assistant_history_max_chars:
            break
        total += len(content)
        kept.append({"role": item.role, "content": content})
    return kept


def _safe_finish(audit: AuditClient, run_id: str, status: str) -> None:
    try:
        audit.finish_run(run_id, status)
    except Exception:  # noqa: BLE001
        logger.warning("助手审计 finish_run 失败", exc_info=True)


@router.post("/assistant/chat", response_model=AssistantResponse)
def assistant_chat(
    request: AssistantRequest,
    x_erp_internal_token: str = Header(default=""),
) -> AssistantResponse:
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="forbidden")
    if request.user_id <= 0:
        raise HTTPException(status_code=400, detail="缺少 user_id")

    question = (request.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")
    if len(question) > 2000:
        raise HTTPException(status_code=400, detail="question 过长")

    run_id = _run_id(request.run_id)
    dept_ids = None if request.data_scope == "all" else (request.dept_ids or [])
    principal = Principal(
        user_id=request.user_id,
        user_name=request.user_name or "",
        dept_ids=dept_ids,
        data_scope=request.data_scope or "dept",
    )

    model = build_chat_model()
    if model is None:
        raise HTTPException(status_code=503, detail="未配置模型，无法使用采购助手")

    # Java BFF 会先生成 run_id 并 startRun，也由它负责 finishRun；
    # 直连调试时由本服务补建并收尾。
    started_here = request.run_id is None
    audit = AuditClient(settings.erp_base_url, settings.erp_internal_token)
    if started_here:
        audit.start_run(run_id, request.user_id, mode="interactive")

    try:
        outcome = run_assistant(
            question=question,
            history=_history(request),
            principal=principal,
            roles=request.roles,
            run_id=run_id,
            model=model,
        )
    except Exception as exc:  # noqa: BLE001
        if started_here:
            _safe_finish(audit, run_id, "failed")
        logger.exception("采购助手执行失败")
        raise HTTPException(status_code=422, detail=f"助手执行失败: {exc}") from exc

    if started_here:
        _safe_finish(audit, run_id,
                     "success" if outcome["status"] == "ok" else "failed")

    if outcome["status"] == "timeout":
        raise HTTPException(status_code=504, detail=outcome.get("error") or "助手响应超时")
    if outcome["status"] == "error":
        raise HTTPException(status_code=422, detail=outcome.get("error") or "助手执行失败")

    return AssistantResponse(**outcome)


@router.post("/assistant/chat/stream")
def assistant_chat_stream(
    request: AssistantRequest,
    x_erp_internal_token: str = Header(default=""),
) -> StreamingResponse:
    """SSE 流式助手：token、工具状态与最终元数据。"""
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="forbidden")
    if request.user_id <= 0:
        raise HTTPException(status_code=400, detail="缺少 user_id")

    question = (request.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question 不能为空")
    if len(question) > 2000:
        raise HTTPException(status_code=400, detail="question 过长")

    run_id = _run_id(request.run_id)
    dept_ids = None if request.data_scope == "all" else (request.dept_ids or [])
    principal = Principal(
        user_id=request.user_id,
        user_name=request.user_name or "",
        dept_ids=dept_ids,
        data_scope=request.data_scope or "dept",
    )
    model = build_chat_model()
    if model is None:
        raise HTTPException(status_code=503, detail="未配置模型，无法使用采购助手")

    audit = AuditClient(settings.erp_base_url, settings.erp_internal_token)
    started_here = request.run_id is None
    if started_here:
        audit.start_run(run_id, request.user_id, mode="interactive")

    async def event_stream():
        status = "failed"
        try:
            async for item in stream_assistant(
                question=question,
                history=_history(request),
                principal=principal,
                roles=request.roles,
                run_id=run_id,
                model=model,
                audit=audit,
            ):
                if item["event"] == "done":
                    status = "success" if item["data"].get("status") in (
                        "ok", "partial") else "failed"
                data = json.dumps(item["data"], ensure_ascii=False)
                yield f"event: {item['event']}\ndata: {data}\n\n"
        except Exception as exc:  # noqa: BLE001
            logger.exception("采购助手流式执行失败")
            data = json.dumps({"message": f"助手流式执行失败: {exc}"},
                              ensure_ascii=False)
            yield f"event: error\ndata: {data}\n\n"
        finally:
            # 流式路径由 agent-svc 负责收尾，避免 BFF 与流式任务重复写状态。
            _safe_finish(audit, run_id, status)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
