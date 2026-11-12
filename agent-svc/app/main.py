import asyncio
import logging
from contextlib import AsyncExitStack, asynccontextmanager, suppress

from fastapi import FastAPI
from starlette.routing import Route

from app.api import assistant, chat, entry, health, supplier_risk, track
from app.config import settings
from app.kb.mcp_server import build_kb_asgi, kb_mcp
from app.mcp.server import build_asgi, mcp_lifespan

log = logging.getLogger(__name__)


async def _backfill_kb_embeddings() -> None:
    """启动时补齐条款向量。失败只记日志，不阻断启动。"""
    try:
        from app.kb.bootstrap import knowledge_store
        await asyncio.to_thread(knowledge_store)
    except Exception:
        log.warning("kb embedding backfill skipped", exc_info=True)


def _start_consumer_task():
    if not (settings.mq_host and settings.consumer_enabled):
        return None
    from app.supplier_risk.trigger import handle_with_supplier_review
    from app.events.consumer import start_consumer

    # 先跑原归因，再 best-effort 触发供应商风险复核；复核失败不影响主事件。
    return asyncio.create_task(
        start_consumer(handle_with_supplier_review, is_processed=None))


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(mcp_lifespan(app))
        if settings.kb_mcp_enabled:
            await stack.enter_async_context(kb_mcp.session_manager.run())
        if settings.kb_backfill_enabled:
            await _backfill_kb_embeddings()
        consumer_task = _start_consumer_task()
        try:
            yield
        finally:
            if consumer_task is not None:
                consumer_task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await consumer_task


app = FastAPI(title="erp-agent-svc", version="0.1.0", lifespan=lifespan)
app.include_router(health.router)
app.include_router(chat.router)
app.include_router(assistant.router)
app.include_router(entry.router)
app.include_router(supplier_risk.router)
app.include_router(track.router)

mcp_asgi = build_asgi()
app.mount("/mcp", mcp_asgi)
# Starlette 的 Mount 只匹配 /mcp/...，补一条精确路由让裸 /mcp 也先过 API Key 认证。
app.router.routes.append(Route("/mcp", endpoint=mcp_asgi))

if settings.kb_mcp_enabled:
    kb_asgi = build_kb_asgi()
    app.mount("/kb/mcp", kb_asgi)
    app.router.routes.append(Route("/kb/mcp", endpoint=kb_asgi))
