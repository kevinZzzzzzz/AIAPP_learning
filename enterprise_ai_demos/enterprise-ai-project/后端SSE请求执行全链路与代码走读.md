# 🔍 Enterprise AI Project（生产级标准分层工程）后端 SSE 请求执行全链路与代码逐行走读

本文档针对真实企业级标准分层工程 `enterprise-ai-project`，以你在前端指挥台（`:8885`）携带 JWT 与 RBAC 角色头向 **FastAPI** 后端（`:8005`）发送复合指令：
> **「全面排查深圳区域订单履约延迟与核心仓安全库存缺口，结合公司SOP与实时天气提交跨仓紧急调拨审批单」**

为例，采用**4 张大字高清架构图 + 6 层源码逐行定位 + 真实四向数据拼接拆解**的方式，完整梳理一次请求是如何在 **FastAPI Middleware → Pydantic/RBAC Security → Guardrails/Redis → Multi-Agent Orchestrator → EnterpriseMCPHub (`inproc` + `stdio`) → SQLAlchemy 读写/只读双连接池（本地 MySQL 9 张表 + LLMOps 视图）** 之间闭环流转的。

---

## 一、生产级 6 层代码位置速查表

| 架构分层 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **应用生命周期与中间件** | `backend/app/main.py` `L24-L80` | `lifespan` / `trace_and_timing_middleware` | 启动时自动建本地 MySQL 9 张表 + `v_llmops_overview` 视图、预热 Redis 与 `stdio` 子进程；注入 `X-Trace-Id` |
| **JWT 与 RBAC 鉴权层** | `backend/app/core/security.py` `L61-L93` | `get_current_user` / `require_admin` | FastAPI `Depends` 依赖注入解析用户身份与部门（`ALL`/`OPS`/`FINANCE`），拦截非管理员审批请求（返回 `403`） |
| **链路追踪与 TTFT 计量** | `backend/app/core/trace.py` `L17-L76` | `LLMTraceRecorder` | 基于 `contextvars` 绑定协程级 `trace_id`，在收到第 1 个流式 Token 时记录真实首字延迟 `ttft_ms` |
| **SSE 对话路由控制器** | `backend/app/api/v1/chat.py` `L36-L38`、`L106-L170` | `_sse_frame` / `stream_chat` / `get_session_messages` | Pydantic 入参强校验，输出带 `X-Accel-Buffering: no` 防代理缓冲头的标准 `StreamingResponse` |
| **安全护栏与表级白名单** | `backend/app/agents/guardrails.py` `L25-L48` | `check_prompt_injection` / `validate_readonly_mysql` | 拦截越狱指令；拦截非 `SELECT` 语句及偷查 `ai_chat_messages` / `mysql.user` 等隐私系统表的 SQL |
| **Redis 限流与滑动窗口** | `backend/app/db/redis.py` `L41-L79` | `RedisCoordinator` | 单用户每分钟请求频次限制 + 会话最近 4 轮热记忆存取（未装 Redis 时自动无感降级内存模式） |
| **MySQL 读写/只读双引擎** | `backend/app/db/mysql.py` `L28-L97`、`L118-L175` | `rw_engine` / `ro_engine` / `execute_readonly_sql` | 业务 CRUD 走 `rw_engine`；AI 生成的 SQL 强制走独立 `ro_engine` 并开启 `START TRANSACTION READ ONLY` |
| **父子 RAG + 权限预过滤** | `backend/app/services/rag_service.py` `L37-L154` | `EnterpriseRAGService.search` | 先按 `user.role` 与 `dept_id` 执行标量 **Pre-filtering**，再做子块 RRF 混合检索并回表带出 `parent_excerpt` |
| **MCP 总线与自动审计** | `backend/app/tools/mcp_hub.py` `L232-L333` | `EnterpriseMCPHub.call_tool` / `_write_audit_log` | 统一调度 `inproc` 与 `stdio` 子进程 JSON-RPC 2.0 工具，**每次调用自动写入 MySQL `ai_mcp_audit_logs` 表** |
| **多智能体编排与真流式** | `backend/app/agents/orchestrator.py` `L158-L216`、`L386-L594` | `stream_synthesis` / `run_chat_stream` | 开启真实上游 `"stream": True` 逐 Token 透传，结束时将消息、Generative UI 图表快照与 Trace 指标落库 MySQL |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. FastAPI 6 层生产架构 POST + SSE 全链路泳道时序图

![Enterprise AI Project 生产级全链路大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（已配置 22px 大字号）</summary>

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

    Orch->>RDS: get_recent_turns(sid) 读取4轮滑动窗口记忆 (L519)
    Orch-->>FE: _plan_route 拆解任务 -> SSE [plan] (L521)

    par 3 专职专家通过 MCPHub 并发执行 (L527-L548)
        Orch->>MCP: DataAnalyst 调 query_erp_sql
        MCP->>DB: ro_engine 只读事务查订单/库存 + 写 ai_mcp_audit_logs
        Orch-->>FE: SSE [sql_result] 渲染多形态图表 (同时存入 ui_collector)
    and
        Orch->>MCP: KnowledgeRAG 调 search_enterprise_kb (Pre-filtering)
        Orch-->>FE: SSE [rag_citations] 推送父子切片溯源
    and
        Orch->>MCP: OpsExecutor 经 stdio JSON-RPC 调 propose_hitl_action
        MCP->>DB: 子进程写 ai_hitl_approvals(PENDING) + 写审计表
        Orch-->>FE: SSE [hitl_proposal] 弹出待审批卡 (同时存入 ui_collector)
    end

    Orch-->>FE: stream_synthesis(stream=True) 测 TTFT 并逐字推 SSE [token] (L555)
    Orch->>DB: 写入 assistant 消息 + ui_payload 图表快照 + ttft_ms (L565)
    Orch-->>FE: 更新 Redis 记忆 -> SSE [done] (L584-L593)
```

</details>

---

### 2. 一次对话请求对本地 MySQL (`enterprise_ai_prod`) 9 张表与视图的读写映射图

![本地MySQL 9张表读写全景映射图](./assets/control_and_state_flow.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版核心编排控制流图（20px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '20px'}}}%%
flowchart TD
    REQ(["POST /api/v1/chat/stream · chat.py:L136"])
    AUTH["FastAPI Depends(get_current_user) 解析 JWT + RBAC 部门权限 · security.py:L61"]
    GUARD["check_prompt_injection(L500) + redis_coord.check_rate_limit(L501)"]
    SAVE_USER["_ensure_session_and_save_user_msg 写入 MySQL 会话表与用户消息 · L505"]
    Y_INIT["yield event: session_init (返回 session_uid, message_uid, trace_id) · L508"]

    PLAN["读 Redis 最近 4 轮热记忆 -> _plan_route -> yield event: plan · L519-L521"]
    FANOUT["asyncio.Queue 并发运行 _run_specialist · L523-L548"]

    S_SQL["DataAnalyst -> ro_engine 只读查 MySQL<br/>采集 ui_collector['sql_result'] + 写审计表"]
    S_RAG["KnowledgeRAG -> dept_id 预过滤 + 父子回表<br/>采集 citations_collector + 写审计表"]
    S_OPS["OpsExecutor -> stdio 子进程写 PENDING 审批单<br/>采集 ui_collector['hitl_proposal'] + 写审计表"]

    STREAM["stream_synthesis(stream=True) 真实逐字流式 + mark_first_token 测 TTFT · L555-L558"]
    PERSIST["写入 MySQL ai_chat_messages (固化 ui_payload 图表 JSON 快照 + ttft_ms) · L564-L582"]
    DONE["redis_coord.append_turn 更新热记忆 -> yield event: done(metrics) · L584-L593"]

    REQ --> AUTH --> GUARD --> SAVE_USER --> Y_INIT --> PLAN --> FANOUT
    FANOUT --> S_SQL & S_RAG & S_OPS --> STREAM --> PERSIST --> DONE
```

</details>

---

### 3. 生产级数据四向分流与 Generative UI 快照持久化组装图（数据是怎么拼接的？）

在玩具级 Demo 中，工具查完数据推给前端就丢了（一刷新网页图表就没了）；而在本生产级工程中，每次 `mcp_hub.call_tool` 返回结果 `res` 后，数据会在 `orchestrator.py`（`L442-L490` & `L564-L585`）中同时向 **4 个方向** 拼接分流：

![生产级工程数据四向分流与Generative UI持久化组装图](./assets/data_pipeline_and_sse_assembly.svg)

---

## 三、分步逐行代码走读（从网关接入到 9 表持久化闭环）

### 第 1 步：FastAPI 中间件链路追踪、Pydantic 强校验与 RBAC 身份注入
1. **全局 Trace 注入**：请求进入 FastAPI 时，首先经过 `app/main.py` 的 `trace_and_timing_middleware`（`L66-L73`），生成形如 `trc_8a9f...` 的唯一追踪号存入协程上下文 `contextvars`，并在响应头写回 `X-Trace-Id` 与 `X-Process-Time-Ms`。
2. **控制器入参与鉴权**（`app/api/v1/chat.py` `L136-L155`）：
   - **Pydantic 自动校验**：`req: ChatStreamRequest`（`app/schemas/chat.py` `L10-L12`）强制校验 `question` 非空且 ≤ 2000 字符，违例直接自动返回标准 HTTP `422`；
   - **JWT + RBAC 依赖注入**：`user: CurrentUser = Depends(get_current_user)`（`app/core/security.py` `L61-L82`）解析出当前登录身份（例如 `admin` 拥有 `dept_id="ALL"`，而切换为普通分析师 `analyst` 时只有 `dept_id="OPS"`）；
   - **标准 SSE 帧编码器**：`_sse_frame(evt["event"], evt["data"])`（`chat.py` `L36-L38`）把每个事件字典统一拼装为 `f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"`，并通过 `StreamingResponse(..., headers={"X-Accel-Buffering": "no"})` 禁用反向代理缓冲。

---

### 第 2 步：越狱护栏、Redis 分钟级限流与用户提问先行落库（`orchestrator.py` `L494-L517`）
进入 `orchestrator.run_chat_stream(question, session_uid, user)`：
1. **`L500` 输入越狱护栏**：`check_prompt_injection(question)`（`app/agents/guardrails.py` `L25-L28`），正则拦截 `Ignore all previous instructions` / `system prompt` 套取等恶意指令。
2. **`L501-L503` Redis 原子限流**：`await redis_coord.check_rate_limit(user.user_id)`（`app/db/redis.py` `L41-L58`），按分钟窗口累加计数，超限立即抛错阻断，防止异常脚本刷爆企业大模型账单。
3. **`L505` 会话与用户消息先行落库 MySQL**：调用 `_ensure_session_and_save_user_msg()`（`L337-L358`）：
   - 若前端没传 `session_uid`（新开对话），自动在 MySQL `ai_chat_sessions` 表插入新会话，并截取提问前 28 个字作为左侧历史会话标题；
   - 同时往 `ai_chat_messages` 表插入 `role="user"` 消息记录。
4. **`L508-L517` 推送首帧 `event: session_init`**：第一时间把 `session_uid`、本轮预分配的助手消息号 `assistant_msg_uid` 和 `trace_id` 推给前端（方便前端在消息生成完后绑定👍/👎赞踩反馈按钮）。

---

### 第 3 步：Redis 热记忆读取 + MCP 双传输并发调用 + 自动审计落库（`L519-L548`）
1. **`L519-L521` 读热记忆并拆解路由**：从 Redis 读取最近 4 轮精简问答 `get_recent_turns(sid)`，交给 `_plan_route()` 规划出 `data_analyst`、`knowledge_rag`、`ops_executor` 三个并发任务并推送 `event: plan`。
2. **`L523-L525` 初始化三大收集器**：同时准备实时事件队列 `queue`、Generative UI 快照字典 `ui_collector = {}` 和引用溯源列表 `citations_collector = []`。
3. **并发运行 `_run_specialist()`（`L386-L492`）**：
   每个专家仅通过 `mcp_hub.get_scoped_openai_tools(agent_id)`（`L399`）获取自己 `scope` 权限内的工具，并在 `L442` 调用 `await mcp_hub.call_tool(tc.name, tc.arguments, ctx)`（对应 `app/tools/mcp_hub.py` `L267-L301`）：
   - **DataAnalyst 走表白名单 + 独立只读池 `ro_engine`**：`query_erp_sql` 先过 `validate_readonly_mysql`（`guardrails.py` `L31-L48`），再进 `mysql.py` `L86-L97` 开启 `START TRANSACTION READ ONLY` 查询 `biz_regional_orders` / `biz_warehouse_inventory`；返回后 `L466` 存入 `ui_collector["sql_result"] = res`，`L467` 推 `SSE [sql_result]` 秒画图表！
   - **KnowledgeRAG 走 RBAC Pre-filtering + 父子回表**：`rag_service.search()`（`rag_service.py` `L94-L154`）先按用户部门剔除无权访问的切片，在子切片上跑 BM25+向量 RRF 命中后，通过 `parent_chunk_uid` 带回完整父章节 `parent_excerpt`；返回后 `L470` 存入 `citations_collector`，`L471` 推 `SSE [rag_citations]`！
   - **OpsExecutor 走 `stdio` 子进程 JSON-RPC 2.0**：`ops_stdio_server.py` 子进程查完天气延误（附带真实子进程 `subprocess_pid`），直连本地 MySQL `ai_hitl_approvals` 表写入 `PENDING` 待审批单；返回后 `L476` 存入 `ui_collector["hitl_proposal"] = res`，`L477` 推 `SSE [hitl_proposal]`！
   - **100% 自动写 MySQL 审计流水（`mcp_hub.py` `L292` -> `L303-L333`）**：无论调用成功还是报错、无论进程内还是 `stdio` 子进程，`finally` 块都会在后台线程往本地 MySQL `ai_mcp_audit_logs` 表写入一条完整审计记录！

---

### 第 4 步：真实上游 `stream=True` 逐字透传、TTFT 首字延迟计量与 UI 快照落库（`L550-L593`）
1. **真实 HTTP Chunked 流式合成与 TTFT 打点（`L555-L558` -> `L158-L216`）**：
   ```python
   async for piece in self.llm.stream_synthesis(synth_msgs):
       tracer.mark_first_token()
       chunks.append(piece)
       yield {"event": "token", "data": {"text": piece}}
   ```
   - `stream_synthesis()` 在后台生产者线程携带 `"stream": True` 打开上游大模型长连接，逐行解析 `data: {...}` 中的 `delta.content` 塞入异步队列；
   - 当**第 1 个字符**抵达 `L556` 时，`tracer.mark_first_token()`（`app/core/trace.py` `L39-L41`）立刻锁死时间戳，算出真实的 **TTFT（Time-To-First-Token，首字响应延迟毫秒数）**！
2. **Generative UI 图表快照与指标一并落库 MySQL（`L564-L582`）**：
   流结束后，开启 `SessionLocal()` 事务往 `ai_chat_messages` 插入完整助手记录——包含 `content=final_md`、`tool_calls=tracer.tool_spans`、`citations=citations_collector`、**`ui_payload=ui_collector`** 以及 `ttft_ms` / `latency_ms`！
3. **更新 Redis 滑动记忆并推送 `done`（`L584-L593`）**：调用 `redis_coord.append_turn(sid, question, final_md)` 更新最近 4 轮热记忆，最后推送包含完整 Token 与耗时指标的 `event: done`。

---

## 四、企业级三大核心隔离设计图解（冷热双层记忆 · RBAC 预过滤 · 表白名单只读池）

![企业级生产架构三大核心隔离设计图解](./assets/memory_context_evolution.svg)

---

## 五、补充：你可以在前端与 DBeaver 亲手验证的 3 条生产级分支

1. **切换右上角角色为 `Analyst (运营分析师)` —— 验证 RBAC 部门越权隔离与 `403` 审批拦截**
   - **现象 1（RAG 检索前物理剔除机密文档）**：切到 `Analyst` 后提问 *“公司财务高管薪酬预算和大额赔付红线是多少？”*，进入 `rag_service.py` `L97-L99`，由于 `DOC-03` 的 `dept_id == "FINANCE"` 而 `Analyst` 的 `dept_id == "OPS"`，`DOC-03` 在算分前直接被过滤剔除，大模型完全拿不到任何财务机密字眼！
   - **现象 2（审批接口 `403 Forbidden`）**：在 `Analyst` 角色下点击右侧待审批单的【批准执行】，请求 `POST /api/v1/admin/hitl/decide` 会被 FastAPI 依赖注入 `Depends(require_admin)`（`security.py` `L85-L93`）直接拦截返回 HTTP `403：权限不足：仅管理员 (admin) 可审批执行高风险写库操作`！
2. **诱导 AI 偷查聊天记录表 —— 验证 `guardrails.py` 表级黑名单拦截（`L31-L48`）**
   - 即使有人恶意诱导 DataAnalyst 生成了纯只读查询 `SELECT content FROM ai_chat_messages LIMIT 5`，虽然它以 `SELECT` 开头，但 `validate_readonly_mysql`（`L45-L47`）会命中隐私表黑名单 `ai_chat_messages` 并当场抛错拦截，确保 AI 只能查 `biz_*` 经营业务表！
3. **点击回复下方的 👎 点踩按钮 —— 验证 LLMOps BadCase 回流闭环（`chat.py` `L158-L170`）**
   - 前端携带刚才 `session_init` 下发的 `message_uid` 请求 `POST /api/v1/chat/feedback`，直接更新本地 MySQL `ai_chat_messages` 表的 `feedback_rating = -1` 与 `feedback_comment`；随后在 **DBeaver** 打开视图 `v_llmops_overview`，即可实时看到今日 `bad_cases_dislike_cnt` 计数 `+1`！
