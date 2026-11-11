"""MCP 身份解析。

MCP 用专用 API Key，不借用登录 JWT：
  - Key 只在 Java 侧存 SHA-256 摘要，Python 不持凭证表读权限；
  - Python 把 Key 交给 Java 内部接口换 principal，权限判定仍然只有一份实现。
"""

from __future__ import annotations

import hashlib
import time
from contextvars import ContextVar, Token
from dataclasses import dataclass

import httpx

from app.config import settings


@dataclass(frozen=True)
class Principal:
    user_id: int
    user_name: str
    dept_ids: list[int] | None
    data_scope: str


class AuthError(Exception):
    pass


_current: ContextVar[Principal | None] = ContextVar("mcp_principal", default=None)
_cache: dict[str, tuple[float, Principal]] = {}


def extract_key(authorization: str, header_key: str) -> str:
    if header_key.strip():
        return header_key.strip()
    raw = (authorization or "").strip()
    if raw.lower().startswith("bearer "):
        return raw[7:].strip()
    return ""


def fingerprint(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def resolve_principal(api_key: str, http: httpx.Client | None = None) -> Principal:
    if not api_key:
        raise AuthError("缺少 API Key")

    cache_key = fingerprint(api_key)
    now = time.monotonic()
    hit = _cache.get(cache_key)
    if hit and hit[0] > now:
        return hit[1]

    client = http or httpx.Client(timeout=5)
    try:
        resp = client.post(
            f"{settings.erp_base_url}/internal/agent/mcp-principal",
            json={"apiKey": api_key},
            headers={"X-ERP-Internal-Token": settings.erp_internal_token},
        )
    finally:
        if http is None:
            client.close()

    if resp.status_code == 401:
        raise AuthError("API Key 无效")
    if resp.status_code != 200:
        raise AuthError("权限解析失败")

    data = resp.json()
    principal = Principal(
        user_id=int(data["userId"]),
        user_name=str(data.get("userName") or ""),
        dept_ids=data.get("deptIds"),
        data_scope=data.get("dataScope") or "dept",
    )
    _cache[cache_key] = (now + settings.principal_cache_seconds, principal)
    return principal


def set_current(principal: Principal) -> Token:
    return _current.set(principal)


def reset_current(token: Token) -> None:
    _current.reset(token)


def current_principal() -> Principal:
    principal = _current.get()
    if principal is None:
        raise AuthError("缺少调用者身份")
    return principal
