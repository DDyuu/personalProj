from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from app.api import chat, health
from app.mcp.server import build_asgi, mcp_lifespan


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_lifespan(app):
        yield


app = FastAPI(title="erp-agent-svc", version="0.1.0", lifespan=lifespan)
app.include_router(health.router)
app.include_router(chat.router)

mcp_asgi = build_asgi()
app.mount("/mcp", mcp_asgi)
# Starlette 的 Mount 只匹配 /mcp/...，补一条精确路由让裸 /mcp 也先过 API Key 认证。
app.router.routes.append(Route("/mcp", endpoint=mcp_asgi))
