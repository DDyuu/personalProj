"""追踪 HTTP 入口。仅内网可达，鉴权走 X-ERP-Internal-Token。"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from app.audit.client import AuditClient
from app.config import settings
from app.llm.client import build_llm
from app.track.service import TrackService
from app.track.tools import TrackTools

logger = logging.getLogger(__name__)

router = APIRouter()


class TrackRequest(BaseModel):
    intent: str
    target_ref: str | None = None
    user_id: int | None = None
    data_scope: str | None = None
    dept_ids: list[int] | None = None


def _effective_dept_ids(request: TrackRequest) -> list[int] | None:
    """把 data_scope 翻译成行级范围：all/1 或未传视为全量。"""
    if request.data_scope is None or request.data_scope in ("1", "all"):
        return None
    return request.dept_ids or []


def _build_track_service(user_id: int | None,
                         dept_ids: list[int] | None = None) -> TrackService:
    llm = build_llm(
        settings.llm_base_url, settings.llm_api_key,
        settings.llm_model, settings.llm_timeout_seconds,
    )
    audit = AuditClient(settings.erp_base_url, settings.erp_internal_token)
    tools = TrackTools(
        ro_dsn=settings.ro_dsn,
        audit_client=audit,
        user_id=user_id,
        dept_ids=dept_ids,
    )
    return TrackService(llm=llm, tools=tools, audit=audit,
                        max_steps=10, total_timeout=60.0)


@router.post("/track")
def track(request: TrackRequest,
          x_erp_internal_token: str | None = Header(default=None,
                                                    alias="X-ERP-Internal-Token")):
    if x_erp_internal_token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="forbidden")

    intent = (request.intent or "").strip()
    if not intent:
        raise HTTPException(status_code=400, detail="intent 不能为空")

    try:
        svc = _build_track_service(request.user_id, _effective_dept_ids(request))
        report = svc.run(
            intent=intent,
            target_ref=request.target_ref,
            user_id=request.user_id,
        )
        return report
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        logger.exception("TrackService.run 意外异常")
        raise HTTPException(status_code=422, detail=f"追踪执行失败: {exc}") from exc
