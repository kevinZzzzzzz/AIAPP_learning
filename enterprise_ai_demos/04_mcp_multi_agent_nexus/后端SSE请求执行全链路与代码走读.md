# 🔍 NexusFlow (项目四 · 本地 MySQL 版) 后端 SSE 请求执行全链路与代码逐行走读

本文档以你在 React 指挥台（`:8884`）发送跨部门复合高管指令：
> **「全面排查深圳区域履约延迟与库存缺口，结合公司SOP给出应急调拨审批预案」**

为例，完整拆解后端如何通过 **Supervisor 动态路由**、**`MCPHub` 零 `if/elif` 插件注册表**、**`asyncio.gather` + `asyncio.Queue` 多专职 Agent 并发推流**、**独立子进程 `stdio` JSON-RPC 2.0 通信** 以及 **本地 MySQL (`nexus_enterprise`) 只读隔离与 HITL 人工审批事务** 完成全套协同的精确代码逻辑。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **本地 MySQL 数据与只读层** | `04_mcp_multi_agent_nexus/backend/db_mysql.py` `L131-L174`、`L280-L370` | `mysql_cursor` / `init_nexus_database` | 自动建库建表（DBeaver 可视）；`readonly=True` 时开启 `START TRANSACTION READ ONLY` 内核级只读保护 |
| **MCP 插件总线核心** | `04_mcp_multi_agent_nexus/backend/mcp_hub.py` `L44-L245` | `InProcessMCPServer` / `StdioMCPClientConnection` / `MCPHub` | 统一管理进程内与 `stdio` 子进程 MCP 服务，按专职 Agent 权限切片工具（`L198`）并字典路由调用（`L209`） |
| **独立子进程 stdio MCP** | `04_mcp_multi_agent_nexus/backend/mcp_servers/ops_stdio_server.py` `L43-L219` | `StdioMCPServer` / `propose_ops_action` | 独立 Python 进程监听 `stdin/stdout` JSON-RPC 2.0，查物流天气并向 MySQL 插入 `PENDING` 审批单 |
| **3 大 MCP 服务挂载** | `04_mcp_multi_agent_nexus/backend/app.py` `L186-L287` | `build_enterprise_mcp_hub` | 注册 `mcp-erp-mysql`、`mcp-knowledge-rag`、`mcp-ops-stdio` 三大插件服务 |
| **Supervisor 与并发编排器** | `04_mcp_multi_agent_nexus/backend/app.py` `L436-L684` | `NexusOrchestrator.run_stream` | 结合多轮会话记忆做 JSON 路由拆解（`L448`），用异步队列并发运行专职专家（`L627`）并流式汇总报告 |
| **HITL 人工审批写库事务** | `04_mcp_multi_agent_nexus/backend/app.py` `L697-L724`、`L790-L796` | `decide_hitl_approval` / `hitl_decide` | 管理员点击【批准执行】后，在 MySQL 读写事务中更新状态并真实给深圳仓 `stock_qty` 增加调拨库存 |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. Supervisor + 3 专职 Agent + stdio MCP + 本地 MySQL 全链路泳道时序图

![NexusFlow 多智能体与MCP总线全链路大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（22px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 150, 'messageMargin': 45}}}%%
sequenceDiagram
    autonumber
    participant FE as React指挥台(:8884)
    participant Sup as Supervisor(app.py)
    participant Ag as 3专职子Agent
    participant Hub as MCPHub(mcp_hub.py)
    participant Sub as stdio子进程
    participant DB as 本地MySQL

    FE->>Sup: POST /api/chat_stream {question, session_id} (L808)
    Sup->>Hub: mcp_hub.warm_up() 握手预热子进程 (L602)
    Sup->>Sup: _plan_route() 结合记忆 JSON 拆解 3 专家任务 (L606)
    Sup-->>FE: SSE [plan] 点亮前端多智能体拓扑图 (L609)

    par 3 个 _run_specialist 协程并发推进 (L628-L648)
        Sup->>Ag: DataAnalyst 仅拿 mcp-erp-mysql 工具
        Ag->>Hub: call_tool("query_erp_sql") (L546)
        Hub->>DB: MySQL READ ONLY 只读事务查询 (db_mysql:L140)
        Ag-->>FE: Queue 实时推 SSE [sql_result] 渲染图表 (L568)
    and
        Sup->>Ag: KnowledgeRAG 仅拿 mcp-knowledge-rag 工具
        Ag->>Hub: call_tool("search_enterprise_sop")
        Ag-->>FE: Queue 实时推 SSE [rag_citations] [DOC-01/02] (L578)
    and
        Sup->>Ag: OpsExecutor 仅拿 mcp-ops-stdio 工具
        Ag->>Hub: call_tool("propose_ops_action")
        Hub->>Sub: stdin/stdout JSON-RPC 2.0 请求 (mcp_hub:L109)
        Sub->>DB: INSERT 写入 hitl_approvals (status=PENDING)
        Ag-->>FE: Queue 实时推 SSE [hitl_proposal] 弹出审批卡 (L583)
    end

    Sup-->>FE: stream_text 流式推 SSE [token] 首席简报 + SSE [done] (L667-L683)
    FE->>Sup: 管理员点批准 -> POST /api/hitl/decide (L790)
    Sup->>DB: MySQL 事务改状态 APPROVED + 深圳仓 stock_qty +80 (L715)
```

</details>

---

### 2. `asyncio.Queue` 并发事件扇入机制与 Scoped 最小权限切片图解

![asyncio.Queue并发事件扇入与MCP权限隔离图解](./assets/control_and_state_flow.svg)

---

## 三、分步逐行代码走读

### 第 1 步：MCP 预热握手与 Supervisor 结合会话记忆拆解任务（`backend/app.py` `L601-L625`）
1. 请求进入 `chat_stream`（`L809-L813`），提取 `question` 和 `session_id` 后调用 `orchestrator.run_stream()`（`L601`）。
2. **`L602` 预热 MCP 总线**：`await self.mcp_hub.warm_up()`（跳到 `mcp_hub.py` `L183-L189`）：
   - 遍历已注册的 3 个 MCP Server；当遍历到 `mcp-ops-stdio` 时，`StdioMCPClientConnection._ensure_started()`（`mcp_hub.py` `L96-L108`）通过 `asyncio.create_subprocess_exec` 真实拉起 `ops_stdio_server.py` 子进程，并通过 `stdin/stdout` 发送第一帧 `{"jsonrpc": "2.0", "method": "initialize", ...}` 完成标准 MCP 握手，建立 `工具名 -> server_id` 的全局路由字典 `_tool_to_server`。
3. **`L603-L607` Supervisor JSON 路由规划**：
   - 取出当前 `session_id` 最近 3 轮对话记忆 `history`，调用 `self._plan_route(question, history)`（`L448-L486`）；
   - 开启 `json_mode=True` 让模型输出结构化分配方案：本例指令同时涉及“延迟与库存数据”、“公司 SOP”与“应急调拨审批预案”，因此 `assignments` 同时选中 `data_analyst`、`knowledge_rag`、`ops_executor` 三个专职专家！
4. **`L609-L624` 推送 `event: plan`**：前端收到后立即点亮拓扑图上的三个专家卡片。

---

### 第 2 步：为什么要用 `asyncio.Queue` + `asyncio.gather` 并发跑 3 个子 Agent？（`backend/app.py` `L627-L648`）
这是本项目最值得学习的异步工程技巧：
```python
queue: asyncio.Queue = asyncio.Queue()
tasks = [
    asyncio.create_task(self._run_specialist(a["agent"], a["task"], question, queue))
    for a in assignments
]
```
- 如果直接写 `results = await asyncio.gather(*tasks)`，因为生成器被阻塞在 `gather` 这一行，前端必须干等**最慢的那个 Agent 彻底跑完**才能一次性看到所有轨迹和图表。
- 代码里的做法是：启动一个后台协程序 `_wait_all()`（`L633-L637`）去等 `gather`，等全部跑完时往 `queue` 塞入一个结束哨兵 `{"event": "_all_agents_finished", "results": results}`；而主协程在 `L640-L646` 执行 `while True: item = await queue.get(); yield item` —— **三个子 Agent 在后台并发执行时，谁先查完一条工具往 `queue.put(...)` 塞入事件，主协程毫秒级就立刻 `yield` 推给前端浏览器！**

---

### 第 3 步：单个专职子 Agent 内部的最小权限切片与零 `if/elif` 工具调用（`backend/app.py` `L487-L599`）
在每个并发运行的 `_run_specialist()` 内部：
1. **Scoped 权限切片（`L496`）**：
   `scoped_tools = await self.mcp_hub.get_scoped_openai_tools(profile["allowed_servers"])`
   - `data_analyst` 只拿到 `inspect_erp_schema` 和 `query_erp_sql`（**它连改库存或提审批单的工具存在都不知道，从物理上杜绝越权**）；
   - 如果你在前端把某个 MCP Server 热插拔关掉了（`srv.enabled = False`），`scoped_tools` 返回空列表，代码直接走 `L512-L520` 推送 `status="disabled"` 优雅跳过，绝不报错崩溃！
2. **零 `if/elif` 字典分发调用（`L546`）**：
   `mcp_res = await self.mcp_hub.call_tool(tc.name, args)`
   - 若调的是 `query_erp_sql`：走进程内 `db_mysql.fetch_limited_with_columns(..., readonly=True)`（`db_mysql.py` `L140` 开启 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY` 查询本地 MySQL），并在 `app.py` `L568` 往 `event_queue` 推 `sql_result` 让前端画图；
   - 若调的是 `propose_ops_action`：`mcp_hub` 自动识别它属于 `mcp-ops-stdio`，把 JSON-RPC 报文序列化后通过管道发给独立子进程 `ops_stdio_server.py`（`L164-L194`），子进程直连本地 MySQL `hitl_approvals` 表执行 `INSERT ... VALUES (..., 'PENDING', ...)`，随后主进程在 `L583` 往 `event_queue` 推 `hitl_proposal`，前端右侧立刻弹出待审批单！

---

### 第 4 步：首席合成官流式汇总 + 人工点击【批准执行】真实改 MySQL 库存（`L650-L724`）
1. **流式合成高管简报（`L651-L683`）**：当 `queue.get()` 拿到 `_all_agents_finished` 哨兵后，把 3 位专家的实测摘要拼接进 `synth_messages`，调用 `self.client.stream_text()` 逐块 `yield {"event": "token", ...}`，并把本轮问答摘要存入 `self.sessions[session_id]`（最多保留最近 6 轮，`L672-L674`），最后推送 `done`。
2. **HITL 人工审批真实写库闭环（`L790-L796` -> `L697-L724`）**：
   当你在前端右侧点击待审批卡片的 **【批准执行】** 时，请求 `POST /api/hitl/decide` 进入 `decide_hitl_approval()`：
   - 开启 MySQL **读写事务** `with mysql_cursor(readonly=False) as cur:`（`L700`）；
   - `L706`：更新 `hitl_approvals` 状态为 `APPROVED`；
   - `L715-L718`：执行 `UPDATE warehouse_inventory SET stock_qty = stock_qty + %s WHERE city = '深圳' AND id = 2`（自动提交事务），此时切到 **DBeaver** 刷新 `warehouse_inventory` 表，就能看到深圳仓库存从 `18` 台真实变成了 `98` 台！
