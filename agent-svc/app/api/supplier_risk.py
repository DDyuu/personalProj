"""供应商风险复核 HTTP 入口。仅内网可达。"""

from __future__ import annotations

import httpx
from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from app.config import settings
from app.supplier_risk.service import build_service

router = APIRouter()
ALLOWED_REVIEW_ROLES = {"admin", "purchase_manager"}


class ReviewRequest(BaseModel):
    supplier_code: str
    period_days: int = 180
    user_id: int = 0
    roles: list[str] = Field(default_factory=list)
    force: bool = False


class BatchReviewRequest(BaseModel):
    period_days: int = 180
    limit: int = Field(default=5, ge=1, le=10)
    min_level: str = "critical"
    user_id: int = 0
    roles: list[str] = Field(default_factory=list)
    force: bool = False


def _require_token(token: str | None) -> None:
    if token != settings.erp_internal_token:
        raise HTTPException(status_code=403, detail="invalid internal token")


def _require_role(roles: list[str] | None, role: str | None = None) -> str:
    values = {str(item) for item in (roles or [])}
    if role:
        values.add(role)
    if not values & ALLOWED_REVIEW_ROLES:
        raise HTTPException(status_code=403, detail="没有供应商风险复核权限")
    return "admin" if "admin" in values else next(iter(values & ALLOWED_REVIEW_ROLES))


@router.get("/supplier/risk/suppliers")
def suppliers(days: int = Query(default=180, ge=1, le=730),
              limit: int = Query(default=50, ge=1, le=200),
              role: str | None = None,
              x_erp_internal_token: str | None = Header(
                  default=None, alias="X-ERP-Internal-Token")):
    _require_token(x_erp_internal_token)
    _require_role(None, role)
    return {"suppliers": build_service().list_suppliers(days, limit)}


@router.post("/supplier/risk/review")
def review(request: ReviewRequest,
           x_erp_internal_token: str | None = Header(
               default=None, alias="X-ERP-Internal-Token")):
    _require_token(x_erp_internal_token)
    _require_role(request.roles)
    code = (request.supplier_code or "").strip()
    if not code or len(code) > 32:
        raise HTTPException(status_code=400, detail="supplier_code 非法")
    try:
        return build_service().review(
            code, request.period_days, user_id=request.user_id,
            force=request.force)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"ERP 内部接口不可用: {exc}") from exc


@router.post("/supplier/risk/review-high-risk")
def review_high_risk(request: BatchReviewRequest,
                     x_erp_internal_token: str | None = Header(
                         default=None, alias="X-ERP-Internal-Token")):
    _require_token(x_erp_internal_token)
    _require_role(request.roles)
    if request.min_level not in ("warn", "critical"):
        raise HTTPException(status_code=400, detail="min_level 只支持 warn/critical")
    return build_service().review_high_risk(
        request.period_days, request.limit, request.min_level,
        user_id=request.user_id, force=request.force)


@router.get("/supplier/risk/reports")
def reports(role: str = "admin",
            limit: int = Query(default=20, ge=1, le=100),
            x_erp_internal_token: str | None = Header(
                default=None, alias="X-ERP-Internal-Token")):
    _require_token(x_erp_internal_token)
    return {"reports": build_service().list_reports(role, limit)}
