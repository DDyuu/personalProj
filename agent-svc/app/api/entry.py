"""单据录入 HTTP 入口。仅内网可达，鉴权走 X-ERP-Internal-Token。"""

from __future__ import annotations

import json
import queue
import threading
from typing import Literal

import httpx
from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.audit.client import AuditClient
from app.config import settings
from app.entry.chat import ChatSessionError, EntryChatService
from app.entry.erp_client import ErpInternalClient
from app.entry.lookup import DbEntryLookup
from app.entry.ocr import UnsupportedDocument
from app.entry.schema import ExtractionError
from app.entry.service import DraftError, EntryService, ExtractCommand
from app.llm.client import build_llm


class ExtractRequest(BaseModel):
    user_id: int
    data_scope: str = "3"
    dept_ids: list[int] | None = None
    file_name: str
    content_type: str = "text/plain"
    content_b64: str = Field(min_length=1)


class ChatRequest(BaseModel):
    action: Literal["start", "answer"]
    user_id: int
    data_scope: str = "3"
    dept_ids: list[int] | None = None
    file_name: str | None = None
    content_type: str = "text/plain"
    content_b64: str | None = None
    session: dict | None = None
    answers: dict | None = None


router = APIRouter()


def build_entry_service() -> EntryService:
    return EntryService(
        lookup=DbEntryLookup(settings.ro_dsn),
        llm=build_llm(settings.llm_base_url, settings.llm_api_key,
                      settings.llm_model, settings.llm_timeout_seconds),
        audit=AuditClient(settings.erp_base_url, settings.erp_internal_token),
        erp=ErpInternalClient(settings.erp_base_url, settings.erp_internal_token),
    )


def build_chat_service() -> EntryChatService:
    return EntryChatService(
        lookup=DbEntryLookup(settings.ro_dsn),
        llm=build_llm(settings.llm_base_url, settings.llm_api_key,
                      settings.llm_model, settings.llm_timeout_seconds),
        audit=AuditClient(settings.erp_base_url, settings.erp_internal_token),
        erp=ErpInternalClient(settings.erp_base_url, settings.erp_internal_token),
    )


def _command(request: ChatRequest) -> ExtractCommand:
    return ExtractCommand(
        user_id=request.user_id,
        file_name=request.file_name or "chat.txt",
        content_type=request.content_type,
        content_b64=request.content_b64 or "",
        data_scope=request.data_scope,
        dept_ids=request.dept_ids,
    )


@router.post("/entry/extract")
def extract(request: ExtractRequest,
            x_erp_internal_token: str | None = Header(default=None, alias="X-ERP-Internal-Token")):
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="invalid internal token")
    if request.user_id <= 0:
        raise HTTPException(status_code=400, detail="user_id 非法")

    try:
        return build_entry_service().extract(ExtractCommand(
            user_id=request.user_id,
            file_name=request.file_name,
            content_type=request.content_type,
            content_b64=request.content_b64,
            data_scope=request.data_scope,
            dept_ids=request.dept_ids,
        ))
    except (UnsupportedDocument, ExtractionError, DraftError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ERP 内部接口不可用: {exc}") from exc


def _validate_chat(request: ChatRequest) -> None:
    if request.user_id <= 0:
        raise HTTPException(status_code=400, detail="user_id 非法")
    if request.action == "start":
        if not request.file_name or not request.content_b64:
            raise HTTPException(status_code=400, detail="文件内容不能为空")
        if len(request.content_b64) > 12_000_000:
            raise HTTPException(status_code=413, detail="文件过大")
    else:
        if not isinstance(request.session, dict):
            raise HTTPException(status_code=400, detail="缺少会话")
        if not isinstance(request.answers, dict):
            raise HTTPException(status_code=400, detail="缺少答案")


@router.post("/entry/chat")
def entry_chat(request: ChatRequest,
               x_erp_internal_token: str | None = Header(default=None,
                                                        alias="X-ERP-Internal-Token")):
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="invalid internal token")
    _validate_chat(request)

    service = build_chat_service()
    command = _command(request)
    try:
        if request.action == "start":
            return service.start(command)
        return service.answer(request.session, request.answers, command)
    except ChatSessionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (UnsupportedDocument, ExtractionError, DraftError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ERP 内部接口不可用: {exc}") from exc


@router.post("/entry/chat/stream")
def entry_chat_stream(request: ChatRequest,
                      x_erp_internal_token: str | None = Header(
                          default=None, alias="X-ERP-Internal-Token")):
    """阶段事件 + 最终结果的 SSE。

    抽取仍是同步结构化流程，不逐 token 输出；这里把“识别中/校验中”
    实时推给前端，结束时一次性下发完整结果。
    """
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="invalid internal token")
    _validate_chat(request)

    def generate():
        events: queue.Queue = queue.Queue()

        def on_stage(stage: str, message: str) -> None:
            events.put(("stage", {"stage": stage, "message": message}))

        def worker() -> None:
            try:
                service = build_chat_service()
                command = _command(request)
                if request.action == "start":
                    result = service.start(command, on_stage=on_stage)
                else:
                    result = service.answer(request.session, request.answers,
                                            command, on_stage=on_stage)
                events.put(("result", result))
            except Exception as exc:  # noqa: BLE001
                events.put(("error", {"message": str(exc)}))
            finally:
                events.put(None)

        threading.Thread(target=worker, daemon=True).start()
        while True:
            item = events.get()
            if item is None:
                break
            event, data = item
            yield f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})
