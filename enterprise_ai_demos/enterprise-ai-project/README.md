# 🏢 Enterprise AI Project —— 企业级 AI 全栈标准工程脚手架

本项目严格按照《企业级 AI 应用开发全流程与从 0 到 1 搭建实战指南》中的**生产级分层目录规范**生成，不再使用手写教学版 `MiniApp`，而是全面采用企业主流生产技术栈构建端到端闭环。

---

## 1. 核心架构与落地特性

- **生产级 FastAPI 网关 (`app/main.py` & `app/api/v1/*`)**：内置 `lifespan` 生命周期连接池管理、官方 `CORSMiddleware`、自动 Swagger 接口文档 (`/docs`)、`X-Trace-Id` 链路追踪头与 `X-Accel-Buffering: no` 防 Nginx 缓冲流式推送。
- **SQLAlchemy 2.0 读写/只读双连接池 + 7 张标准 MySQL 表 (`app/db/models.py` & `mysql.py`)**：
  - 自动在本地 MySQL 创建 `enterprise_ai_prod` 库（可在 **DBeaver** 中直接刷新查看全部表与中文注释）；
  - AI 基础设施 5 表：`ai_chat_sessions`、`ai_chat_messages`（含 `ui_payload` 图表 JSON 快照、`ttft_ms` 首字延迟与 `feedback_rating` 点赞/点踩）、`kb_documents`、`kb_document_chunks`（含 `content_hash` SHA-256 防重复向量化）、`ai_hitl_approvals`；
  - Text-to-SQL 查询强制走独立 `ro_engine` 并开启 `SET SESSION TRANSACTION READ ONLY` 只读事务隔离。
- **Redis 会话记忆与限流 (`app/db/redis.py`)**：支持多轮滑动窗口上下文与单用户分钟级频率限制（若本地未启动 Redis，自动无感降级为进程内缓存，零报错启动）。
- **RBAC 角色鉴权 + RAG 部门权限前置过滤 (`app/core/security.py` & `app/services/rag_service.py`)**：
  - 前端右上角支持一键切换 **`👑 Admin 管理员`** 与 **`👤 Analyst 业务员 (OPS部门)`**；
  - `Analyst` 角色检索财务机密文档 `[DOC-03]` 时会被 Pre-filtering 自动屏蔽，点击高危审批单时会被 FastAPI `Depends(require_admin)` 返回 `403 Forbidden`。

---

## 2. 快速启动步骤

### 第一步：安装后端依赖并启动 FastAPI（端口 `8005`）

```bash
cd enterprise_ai_demos/enterprise-ai-project/backend
python3 -m pip install -r requirements.txt
python3 -m app.main
```
- 后端启动后会自动在本地 MySQL 初始化 `enterprise_ai_prod` 数据库与 7 张表（默认复用 `.env` 中的 `root` / `a123456`）；
- 打开浏览器访问 **Swagger 自动接口文档**：`http://127.0.0.1:8005/docs`。

### 第二步：启动 React + TypeScript 前端工作台（端口 `8885`）

```bash
cd enterprise_ai_demos/enterprise-ai-project/frontend
pnpm install
pnpm dev
```
浏览器打开：**`http://localhost:8885`**

### （可选）第三步：使用 Docker Compose 启动本地 Redis 与 Qdrant
```bash
cd enterprise_ai_demos/enterprise-ai-project
docker compose up -d redis qdrant
```
重启后端后，顶部状态栏的 Redis 模式会自动从 `memory-fallback` 切换为 `redis-live`。
