"""
企业级 AI 应用 FastAPI 主入口（替代教学版手写 MiniApp）
======================================================
启动方式（在 `enterprise-ai-project/backend` 目录下）：
  uvicorn app.main:app --host 127.0.0.1 --port 8005 --reload
  # 或直接运行：
  python3 -m app.main
Swagger 在线接口文档自动生成地址：
  http://127.0.0.1:8005/docs
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import chat, hitl, knowledge
from app.core.config import settings
from app.core.trace import new_trace_id
from app.db.mysql import init_mysql_schema_and_seed
from app.db.redis import redis_coord
from app.services.rag_service import rag_service


@asynccontextmanager
async def lifespan(_: FastAPI):
    print(f"🗄️  [Lifespan] 正在连接本地 MySQL 并校验 7 张标准生产表: {settings.mysql_dsn_safe}")
    counts = init_mysql_schema_and_seed()
    await redis_coord.init()
    chunk_total = rag_service.reload_index()
    print(f"✅ [Lifespan] 数据库初始化就绪: {counts} | RAG 索引切片: {chunk_total} | Redis 模式: {redis_coord.backend_mode}")
    print("📖 [Swagger] 自动 OpenAPI 接口文档: http://127.0.0.1:8005/docs")
    yield
    await redis_coord.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="企业级 AI 全栈标准脚手架：FastAPI + SQLAlchemy(MySQL 读写/只读分离) + Redis 限流记忆 + Hybrid RAG 部门权限隔离 + HITL 审批",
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
    """统一注入 X-Trace-Id 与 X-Process-Time-Ms 响应头，便于线上排障"""
    tid = request.headers.get("X-Trace-Id") or new_trace_id()
    t0 = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Trace-Id"] = tid
    response.headers["X-Process-Time-Ms"] = str(int((time.perf_counter() - t0) * 1000))
    return response


app.include_router(chat.router, prefix="/api/v1")
app.include_router(knowledge.router, prefix="/api/v1")
app.include_router(hitl.router, prefix="/api/v1")


@app.get("/")
async def root_health():
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "docs_url": "http://127.0.0.1:8005/docs",
        "frontend_url": "http://localhost:8885",
        "mysql": settings.mysql_dsn_safe,
        "redis_mode": redis_coord.backend_mode,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8005, reload=False)
