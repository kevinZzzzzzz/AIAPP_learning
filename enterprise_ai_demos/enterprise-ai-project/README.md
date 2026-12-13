# 🏢 Enterprise AI Project —— 企业级 AI 全栈参考工程（本地 MySQL + DBeaver + MCP 双传输总线 + LLMOps）

本项目按照《企业级 AI 应用开发全流程与从 0 到 1 搭建实战指南》标准分层目录构建，**真实直连本地 MySQL (`127.0.0.1:3306`)**，支持在 **DBeaver** 中实时观测全部 9 张生产数据表与统计视图，并内置完整的 **MCP（Model Context Protocol）多传输层插件总线** 与 **LLMOps 自动化评测中心**。

---

## 1. 全量企业级功能矩阵

| 模块 | 代码路径 | 已落地的真实功能 |
| :--- | :--- | :--- |
| **本地 MySQL 9 表 + 只读事务** | `backend/app/db/models.py`<br/>`backend/app/db/mysql.py` | 自动创建 `enterprise_ai_prod` 库、9 张带完整中文注释的 InnoDB 表与 `v_llmops_overview` 统计视图；区分业务读写连接池与 Text-to-SQL 专用 `START TRANSACTION READ ONLY` 只读事务连接池 |
| **完整 Alembic 数据库迁移** | `backend/alembic/versions/001_init_enterprise_tables.py` | 完整定义 9 张表与联合索引的 `op.create_table` / `op.drop_table`，支持 `alembic upgrade head` |
| **真实 MCP 双传输层总线** | `backend/app/tools/mcp_hub.py`<br/>`backend/app/mcp_servers/ops_stdio_server.py` | 同时挂载 2 个 `inproc` 高速 MCP 服务与 **1 个真实独立 Python 子进程 `stdio` JSON-RPC 2.0 MCP 服务**（支持 `tools/list`、`tools/call`、`resources/list`、`resources/read`、`prompts/list`）；支持前端在线热插拔与单步沙盒调试，每次调用自动写入 MySQL `ai_mcp_audit_logs` |
| **父子切片 RAG + 部门权限隔离** | `backend/app/services/rag_service.py` | SHA-256 防重复向量化、Parent-Child 父子上下文关联、BM25 + Bi-gram 向量 RRF 混合检索、以及按登录角色 (`admin` vs `analyst`) 的标量前置过滤（Pre-filtering） |
| **RBAC 鉴权 + HITL 人工审批** | `backend/app/core/security.py`<br/>`backend/app/api/v1/hitl.py` | JWT Token + `Depends(require_admin)` 角色校验；`stdio` MCP 子进程仅能向 MySQL 写入 `PENDING` 审批单，需 `admin` 点击【批准执行】才在同一 MySQL 事务内扣减上海总仓、增加深圳仓库存 |
| **真实上游 SSE 流 + LLMOps 评测** | `backend/app/agents/orchestrator.py`<br/>`backend/app/services/eval_service.py` | 开启真实 `"stream": True` 逐 Token 流式透传并采集真实 `ttft_ms` 首字延迟；内置 6 项 Golden Dataset 自动化安全与召回基准评测并落库 `ai_eval_runs` |

---

## 2. 本地 MySQL + DBeaver 9 张核心表与视图一览

启动后端后，在 **DBeaver** 中刷新本地 `127.0.0.1:3306`，展开 `enterprise_ai_prod` 库即可看到：
1. `ai_chat_sessions` —— 多轮对话会话主表
2. `ai_chat_messages` —— 对话消息明细、图表 JSON 快照 (`ui_payload`)、TTFT 延迟与点赞/点踩 (`feedback_rating`)
3. `kb_documents` —— 知识库原始文档、SHA-256 哈希与部门可见权限 (`ALL` / `OPS` / `FINANCE`)
4. `kb_document_chunks` —— 知识库子切片与父章节全文 (`parent_chunk_uid`)
5. `ai_hitl_approvals` —— Human-in-the-Loop 高危操作人工审批单
6. `ai_mcp_audit_logs` —— **MCP 插件总线（含 `stdio` 子进程 JSON-RPC）每次工具调用的耗时与入参审计流水**
7. `ai_eval_runs` —— **LLMOps 自动化基准评测历史得分与明细表**
8. `biz_regional_orders` —— ERP 区域经营订单表（312 条跨城市仿真数据）
9. `biz_warehouse_inventory` —— ERP 核心仓库存表（审批跨仓调拨后实时变化）
10. **视图 `v_llmops_overview`** —— 按日汇总回复量、平均 TTFT、总 Token 消耗与 BadCase 数（相关排查 SQL 见 `backend/init_mysql_dbeaver.sql`）

---

## 3. 快速启动与联调步骤

### 第一步：确认 `.env` 中的本地 MySQL 密码
项目根目录下已生成 `.env`（默认 `MYSQL_HOST=127.0.0.1`、`MYSQL_PORT=3306`、`MYSQL_USER=root`、`MYSQL_PASSWORD=a123456`，并自动继承上层目录的 `AI_API_KEY`）。

### 第二步：启动 FastAPI 后端（端口 `8005`）
```bash
cd enterprise_ai_demos/enterprise-ai-project/backend
python3 -m pip install -r requirements.txt
python3 -m app.main
```
- Swagger 自动接口文档：**`http://127.0.0.1:8005/docs`**

### 第三步：启动 React 三合一指挥台前端（端口 `8885`）
```bash
cd enterprise_ai_demos/enterprise-ai-project/frontend
pnpm install
pnpm dev
```
- 浏览器访问：**`http://localhost:8885`**
  - **Tab 1（多智能体协同对话台）**：查看实时智能体拓扑状态、切换柱状/折线/明细表并导出 CSV、测试 RBAC 权限隔离与 HITL 审批；
  - **Tab 2（MCP 插件总线与 JSON-RPC 审计）**：查看 `stdio` 子进程 PID、在线热插拔 MCP 服务、单步调试工具或读取 `mcp://ops/live-mysql-inventory` 资源，实时查看 MySQL 审计流水；
  - **Tab 3（LLMOps 可观测与自动化评测）**：一键运行 6 项企业基准评测集并查看点踩 BadCase 回流池。
