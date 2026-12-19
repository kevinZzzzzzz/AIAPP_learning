# 🔍 Enterprise AI Project（生产级标准分层工程）后端 SSE 请求执行全链路与代码逐行走读

本文档针对真实企业级分层脚手架 `enterprise-ai-project`，拆解当浏览器（`:8885`）携带 JWT 与 RBAC 角色头向 **FastAPI** 后端（`:8005`）发起 `POST /api/v1/chat/stream` 请求（例如：**「全面排查深圳区域订单履约延迟与核心仓安全库存缺口，结合公司SOP与实时天气提交跨仓紧急调拨审批单」**）时，请求是如何在 **Controller → Security/Trace → Guardrails/Redis → Orchestrator → MCPHub (`inproc` + `stdio`) → SQLAlchemy 双连接池（本地 MySQL 9 张表）** 之间逐层流转的。

---

## 一、生产级分层代码位置速查表

| 架构分层 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **应用入口与中间件** | `backend/app/main.py` `L24-L80` | `lifespan` / `trace_and_timing_middleware` | 启动时初始化本地 MySQL 9 张表 + `v_llmops_overview` 视图、预热 Redis 与 `mcp_hub` 子进程；为每个请求注入 `X-Trace-Id` |
| **JWT 与 RBAC 鉴权层** | `backend/app/core/security.py` `L61-L93` | `get_current_user` / `require_admin` | FastAPI `Depends` 依赖注入解析用户身份与部门（`ALL`/`OPS`/`FINANCE`），拦截非管理员审批请求（返回 `403`） |
| **链路追踪与 TTFT 计量** | `backend/app/core/trace.py` `L17-L76` | `LLMTraceRecorder` | 基于 `contextvars` 绑定协程级 `trace_id`，在收到首个流式 Token 时记录真实首字延迟 `ttft_ms` |
| **SSE 对话路由控制器** | `backend/app/api/v1/chat.py` `L118-L152` | `stream_chat` / `submit_message_feedback` | Pydantic `ChatStreamRequest` 入参校验，返回带 `X-Accel-Buffering: no` 头的标准 `StreamingResponse` |
| **安全护栏层** | `backend/app/agents/guardrails.py` `L25-L48` | `check_prompt_injection` / `validate_readonly_mysql` | 拦截越狱指令；拦截非 `SELECT` 语句及针对 `ai_chat_messages` / `mysql.user` 等隐私系统表的越界查询 |
| **Redis 限流与滑动窗口** | `backend/app/db/redis.py` `L41-L79` | `RedisCoordinator` | 单用户每分钟请求频次限制 + 会话最近 4 轮滑动窗口上下文存取（未装 Redis 时自动无感降级内存模式） |
| **MySQL 读写/只读双引擎** | `backend/app/db/mysql.py` `L28-L97` | `rw_engine` / `ro_engine` / `execute_readonly_sql` | 业务 CRUD 走 `rw_engine`；AI 生成的 SQL 强制走独立 `ro_engine` 并开启 `START TRANSACTION READ ONLY` |
| **父子 RAG + 权限过滤** | `backend/app/services/rag_service.py` `L86-L154` | `EnterpriseRAGService.search` | 先按 `user.role` 与 `dept_id` 执行标量 **Pre-filtering**，再做 BM25+向量 RRF 融合并带回 `parent_excerpt` |
| **MCP 总线与审计落库** | `backend/app/tools/mcp_hub.py` `L247-L315` | `EnterpriseMCPHub.call_tool` | 统一调度 `inproc` 与 `stdio` 子进程 JSON-RPC 2.0 工具，**每次调用自动写入 MySQL `ai_mcp_audit_logs` 表** |
| **多智能体协同与真流式** | `backend/app/agents/orchestrator.py` `L158-L216`、`L494-L593` | `stream_synthesis` / `run_chat_stream` | 开启真实上游 `"stream": True` 逐 Token 透传，并在结束时把消息、图表 JSON 快照与 Trace 指标落库 MySQL |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. FastAPI 6 层生产架构 POST + SSE 全链路泳道时序图

![Enterprise AI Project 生产级全链路大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（22px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 150, 'messageMargin': 45}}}%%
sequenceDiagram
    autonumber
    participant FE as React指挥台(:8885)
    participant API as FastAPI+RBAC(:8005)
    participant Orch as Orchestrator
    participant RDS as Redis限流/记忆
    participant MCP as MCPHub+stdio
    participant DB as 本地MySQL(9表)

    FE->>API: POST /api/v1/chat/stream (Bearer JWT + X-User-Role)
    API->>Orch: Depends(get_current_user) + Pydantic校验 -> run_chat_stream (L494)
    Orch->>RDS: check_prompt_injection(L500) + check_rate_limit(L501)
    Orch->>DB: 写入 ai_chat_sessions 与 user 消息 (L505)
    Orch-->>FE: SSE [session_init] 返回 session_uid 与 trace_id (L508)

    Orch->>RDS: get_recent_turns(sid) 读取滑动窗口记忆 (L519)
    Orch-->>FE: _plan_route 拆解任务 -> SSE [plan] (L521)

    par 3 专职专家通过 MCPHub 并发执行 (L527-L548)
        Orch->>MCP: DataAnalyst 调 query_erp_sql
        MCP->>DB: ro_engine 只读事务查订单/库存 + 写 ai_mcp_audit_logs
        Orch-->>FE: SSE [sql_result] 渲染多形态图表
    and
        Orch->>MCP: KnowledgeRAG 调 search_enterprise_kb (Pre-filtering)
        Orch-->>FE: SSE [rag_citations] 推送父子切片溯源
    and
        Orch->>MCP: OpsExecutor 经 stdio JSON-RPC 调 propose_hitl_action
        MCP->>DB: 子进程写 ai_hitl_approvals(PENDING) + 写审计表
        Orch-->>FE: SSE [hitl_proposal] 弹出待审批卡
    end

    Orch-->>FE: stream_synthesis(stream=True) 测 TTFT 并逐字推 SSE [token] (L555)
    Orch->>DB: 写入 assistant 消息 + ui_payload 图表快照 + ttft_ms (L565)
    Orch-->>FE: 更新 Redis 记忆 -> SSE [done] (L584-L593)
```

</details>

---

### 2. 一次请求对本地 MySQL (`enterprise_ai_prod`) 9 张表与视图的读写映射图

![本地MySQL 9张表读写全景映射图](./assets/control_and_state_flow.svg)

---

## 三、分步逐行代码走读

### 第 1 步：FastAPI 中间件、Pydantic 强校验与 RBAC 身份注入
1. 请求到达 FastAPI 时，先穿过 `app/main.py` 的 `trace_and_timing_middleware`（`L66-L73`），自动生成全局唯一的 `trace_id`（如 `trc_8a9f...`）存入协程上下文变量 `contextvars`。
2. 进入 `app/api/v1/chat.py` 的 `@router.post("/stream")`（`L118-L137`）：
   - **Pydantic 强校验**：自动用 `ChatStreamRequest`（`app/schemas/chat.py` `L10-L12`）校验 `question` 非空且长度 ≤ 2000，不合法直接自动返回标准 HTTP `422`；
   - **RBAC 依赖注入**：`user: CurrentUser = Depends(get_current_user)`（`app/core/security.py` `L61-L82`）校验 `Authorization: Bearer <jwt>` 与演示角色头，解析出当前用户是 `admin`（`dept_id="ALL"`）还是 `analyst`（`dept_id="OPS"`）；
   - 返回 `StreamingResponse(..., media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})` —— 这里的 `X-Accel-Buffering: no` 专门用来防止生产环境 Nginx 缓冲吞掉流式打字机效果。

---

### 第 2 步：安全护栏、Redis 频率限制与会话首帧持久化（`orchestrator.py` `L494-L517`）
进入 `orchestrator.run_chat_stream(question, session_uid, user)`：
1. **`L500` 输入越狱护栏**：`check_prompt_injection(question)`（`app/agents/guardrails.py` `L25-L28`），一旦发现 `Ignore all previous instructions` 等注入特征立即抛异常并通过 SSE `error` 帧拦截。
2. **`L501-L503` Redis 分钟级限流**：`await redis_coord.check_rate_limit(user.user_id)`（`app/db/redis.py` `L41-L58`），用 `INCR ent_ai:rl:<user>:<minute>` 防止单用户恶意刷爆 Token 账单。
3. **`L505` 用户提问先行落库 MySQL**：调用 `_ensure_session_and_save_user_msg()`（`L337-L358`），如果是新对话则在 `ai_chat_sessions` 新建一行并截取问题前 28 字作为侧边栏会话标题，同时往 `ai_chat_messages` 写入 `role="user"` 记录。
4. **`L508-L517` 推送首帧 `session_init`**：把 `session_uid`、本轮预分配的 `message_uid` 和 `trace_id` 先推给前端。

---

### 第 3 步：Redis 滑动窗口读取 + MCP 双传输并发调用 + MySQL 全量审计（`L519-L548`）
1. **`L519-L521` 读取短期记忆并拆解路由**：从 Redis 拉取最近 4 轮精简问答 `get_recent_turns(sid)`（不把几十轮全量历史塞进 Prompt，严格控制 Token 成本），由 `_plan_route()` 拆出 3 个专职专家并推送 `event: plan`。
2. **并发运行 `_run_specialist()`（`L386-L492`）**：
   每个专家仅从 `mcp_hub.get_scoped_openai_tools(agent_id)`（`L399`）获取自己权限域内的启用工具，并通过 `await mcp_hub.call_tool(tc.name, tc.arguments, ctx)`（`L442` -> `app/tools/mcp_hub.py` `L247-L283`）统一执行：
   - **DataAnalyst 走只读连接池 `ro_engine`**：`query_erp_sql` 先过 `validate_readonly_mysql`（`guardrails.py` `L31-L48`，连 `SELECT * FROM ai_chat_messages` 这种偷查聊天隐私表的语句都会被表级白名单拦下！），再进 `mysql.py` `L86-L97` 开启 `START TRANSACTION READ ONLY` 查数据并推送 `sql_result`；
   - **KnowledgeRAG 走部门权限 Pre-filtering + 父子回表**：`rag_service.search()`（`rag_service.py` `L93-L98`）先按 `user.role == "admin" or ch["dept_id"] in ("ALL", user.dept_id)` 过滤候选集（切到 `Analyst` 角色时财务机密 `DOC-03` 在检索前就被物理剔除），命中子切片后随路带回 `parent_excerpt` 完整章节上下文；
   - **OpsExecutor 走真实 `stdio` 子进程 JSON-RPC 2.0**：`ops_stdio_server.py` 独立进程查完实时天气后，在 `L254-L266` 直连本地 MySQL `ai_hitl_approvals` 表插入 `PENDING` 待审批单；
   - **自动审计落库（`mcp_hub.py` `L286-L315`）**：不管是进程内还是子进程工具，每调一次都会自动往 MySQL `ai_mcp_audit_logs` 表写入一条包含 `trace_id`、`server_id`、`transport`、`caller_agent`、`user_role`、`cost_ms` 的审计流水！

---

### 第 4 步：真流式逐字透传、真实 TTFT 采集与 UI 快照持久化（`orchestrator.py` `L550-L593`）
1. **真实上游 `stream=True` 逐 Token 解析（`L555-L558` -> `L158-L216`）**：
   - `stream_synthesis()` 在后台线程携带 `"stream": True` 请求大模型网关，按行读取 `data: {...}` 帧抠出 `delta.content` 放入队列；
   - 当**第 1 个字符**到达 `L556` 时，立即触发 `tracer.mark_first_token()`（`app/core/trace.py` `L39-L41`），精确算出真实的首字响应延迟 `ttft_ms`！
2. **Generative UI 快照落库 MySQL（`L564-L582`）**：
   流式输出完毕后，把完整的 `AIChatMessage` 写入本地 MySQL `ai_chat_messages` 表——特别注意 `L573` 的 `ui_payload=ui_collector`：它把本轮生成的图表数据 `sql_result` 和审批单快照以 `JSON` 列存入了 MySQL！**因此当你在前端刷新网页或点击左侧历史会话（`GET /api/v1/chat/sessions/{uid}/messages`）时，当时的折线图/柱状图能原封不动重新渲染出来。**
3. **闭环收尾（`L584-L593`）**：将本轮问答摘要追加回 Redis 滑动窗口，最后推送携带 `trace_id`、`ttft_ms`、`latency_ms`、`total_tokens` 的 `done` 事件。
