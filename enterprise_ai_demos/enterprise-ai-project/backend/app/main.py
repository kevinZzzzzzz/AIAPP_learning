"""
企业级 AI 应用 FastAPI 生产主入口
==================================
启动时在 `lifespan` 中完成三大初始化：
1. 真实连接本地 MySQL (`enterprise_ai_prod`)，校验 9 张标准表 + `v_llmops_overview` 视图并幂等写入种子数据；
2. 初始化 Redis 会话滑动窗口与限流器（未启动 Redis 时自动无感降级）；
3. 预热 `mcp_hub`（拉起 `ops_stdio_server.py` 独立子进程并完成 MCP 2024-11-05 JSON-RPC 2.0 `initialize` 握手）。
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import chat, eval as eval_router, hitl, knowledge, mcp
from app.core.config import settings
from app.core.trace import new_trace_id
from app.db.mysql import check_mysql_live_health, init_mysql_schema_and_seed
from app.db.redis import redis_coord
from app.services.rag_service import rag_service
from app.tools.registry import mcp_hub


@asynccontextmanager
async def lifespan(_: FastAPI):
    print(f"🗄️  [Lifespan] 正在直连本地 MySQL 并初始化 9 张生产表 + LLMOps 视图: {settings.mysql_dsn_safe}")
    counts = init_mysql_schema_and_seed()
    health = check_mysql_live_health()
    await redis_coord.init()
    chunk_total = rag_service.reload_index()
    await mcp_hub.warm_up()
    stdio_meta = mcp_hub.servers["mcp-ops-stdio"].runtime_meta
    print(
        f"✅ [Lifespan] MySQL {health['mysql_version']} 已就绪 (Ping {health['ping_ms']}ms, 只读隔离={health['readonly_tx_isolated']}) | "
        f"表统计: {counts}"
    )
    print(
        f"🔌 [MCPHub] 已挂载 3 个 MCP Servers (stdio 子进程 PID={stdio_meta.get('pid')}) | "
        f"RAG 切片: {chunk_total} | Redis: {redis_coord.backend_mode}"
    )
    print("📖 [Swagger] 自动 OpenAPI 接口文档: http://127.0.0.1:8005/docs")
    yield
    await mcp_hub.shutdown()
    await redis_coord.close()


app = FastAPI(
    title=settings.app_name,
    version="2.0.0",
    description=(
        "企业级 AI 全栈参考工程：FastAPI + SQLAlchemy(本地 MySQL 9 张表 & 读写/只读分离) + "
        "MCP 双传输层插件总线(inproc + 真实 stdio 子进程 JSON-RPC 2.0) + "
        "Hybrid RAG(父子切片 + 部门权限 Pre-filtering) + HITL 人工审批 + LLMOps 自动化评测"
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def trace_and_timing_middleware(request: Request, call_next):
    tid = request.headers.get("X-Trace-Id") or new_trace_id()
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Trace-Id"] = tid
    response.headers["X-Process-Time-Ms"] = str(int((time.perf_counter() - t0) * 1000))
    return response


app.include_router(chat.router, prefix="/api/v1")
app.include_router(knowledge.router, prefix="/api/v1")
app.include_router(hitl.router, prefix="/api/v1")
app.include_router(mcp.router, prefix="/api/v1")
app.include_router(eval_router.router, prefix="/api/v1")


@app.get("/")
async def root_health():
    return {
        "service": settings.app_name,
        "version": "2.0.0",
        "docs_url": "http://127.0.0.1:8005/docs",
        "frontend_url": "http://localhost:8885",
        "mysql": check_mysql_live_health(),
        "redis_mode": redis_coord.backend_mode,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8005, reload=False)
