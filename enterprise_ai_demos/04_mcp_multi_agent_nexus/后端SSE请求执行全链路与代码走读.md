# 🔍 NexusFlow (项目四 · MCP 插件总线 + 多智能体协同 · 本地 MySQL 版) 后端 SSE 请求执行全链路与代码逐行走读

本文档以你在 React 指挥台（`:8884`）发送跨部门复合高管指令：
> **「全面排查深圳区域履约延迟与库存缺口，结合公司SOP给出应急调拨审批预案」**

为例，采用**全链路高清图集 + 逐行源码定位 + 跨进程报文拆解**的方式，完整梳理后端如何通过 **Supervisor 动态 JSON 路由**、**`MCPHub` 零 `if/elif` 插件注册表**、**`asyncio.gather` + `asyncio.Queue` 多专职 Agent 并发推流**、**独立子进程 `stdio` JSON-RPC 2.0 通信** 以及 **本地 MySQL (`nexus_enterprise`) 会话级只读隔离与 HITL 人工审批写事务** 完成全套企业级协同的。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **本地 MySQL 数据与只读层** | `04_mcp_multi_agent_nexus/backend/db_mysql.py` `L144-L202`、`L282-L370` | `mysql_cursor` / `fetch_limited_with_columns` / `init_nexus_database` | 自动建库建 4 张业务表（DBeaver 可直连）；`readonly=True` 时开启 `START TRANSACTION READ ONLY` 内核级只读保护 |
| **MCP 插件总线核心** | `04_mcp_multi_agent_nexus/backend/mcp_hub.py` `L44-L245` | `InProcessMCPServer` / `StdioMCPClientConnection` / `MCPHub` | 统一管理进程内与 `stdio` 子进程 MCP 服务，按专职 Agent 白名单切片工具（`L198`）并字典路由调用（`L209`） |
| **独立子进程 stdio MCP** | `04_mcp_multi_agent_nexus/backend/mcp_servers/ops_stdio_server.py` `L43-L219` | `StdioMCPServer` / `propose_ops_action` | 独立 Python 子进程监听 `stdin/stdout` JSON-RPC 2.0，查物流台风延误并向本地 MySQL 插入 `PENDING` 审批单 |
| **3 大 MCP 服务挂载** | `04_mcp_multi_agent_nexus/backend/app.py` `L186-L287` | `build_enterprise_mcp_hub` | 注册 `mcp-erp-mysql`（只读查库）、`mcp-knowledge-rag`（混合检索）、`mcp-ops-stdio`（子进程执行提案） |
| **Supervisor 与并发编排器** | `04_mcp_multi_agent_nexus/backend/app.py` `L436-L684` | `NexusOrchestrator.run_stream` | 结合多轮会话记忆做 JSON 路由拆解（`L448`），用异步队列并发运行 3 位专职专家（`L627`）并流式汇总高管报告 |
| **HITL 人工审批写库事务** | `04_mcp_multi_agent_nexus/backend/app.py` `L697-L724`、`L790-L796` | `decide_hitl_approval` / `hitl_decide` | 管理员点击【批准执行】后，开启 MySQL 读写事务更新状态并真实给深圳仓 `stock_qty` 增加调拨库存 |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. Supervisor + 3 专职 Agent + stdio MCP 子进程 + 本地 MySQL 全链路泳道时序图

![NexusFlow 多智能体与MCP总线全链路大字高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（已配置 22px 大字号）</summary>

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
        Hub->>DB: MySQL READ ONLY 只读事务查询 (db_mysql:L144)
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

### 2. `asyncio.Queue` 并发事件扇入总线与 Scoped 最小权限切片图解

![asyncio.Queue并发事件扇入与MCP权限隔离图解](./assets/control_and_state_flow.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版并发扇入控制流图（20px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '20px'}}}%%
flowchart TD
    START(["进入 run_stream(question, session_id) · L601"])
    WARM["mcp_hub.warm_up() 拉起 stdio 子进程并完成 JSON-RPC initialize 握手 · L602"]
    PLAN["_plan_route(question, history[-3:]) · json_mode=True 输出 assignments · L606"]
    Y_PLAN["yield event: plan 点亮前端协同拓扑图 · L609"]

    FORK["创建 asyncio.Queue() + 并行启动 N 个 _run_specialist 协程 · L627-L637"]
    T1["DataAnalyst 协程<br/>白名单: mcp-erp-mysql<br/>MySQL READ ONLY 查订单与库存"]
    T2["KnowledgeRAG 协程<br/>白名单: mcp-knowledge-rag<br/>MySQL sop_documents RRF 检索"]
    T3["OpsExecutor 协程<br/>白名单: mcp-ops-stdio<br/>跨进程 JSON-RPC 提 PENDING 审批单"]

    Q_LOOP{"while True: item = await queue.get() · L640"}
    Y_ITEM["毫秒级实时 yield item 刷给浏览器<br/>(agent_start / tool_call / sql_result / rag_citations / hitl_proposal)"]
    SYNTH["收到 _all_agents_finished 哨兵 -> Chief Synthesizer stream_text 流式总结 · L651-L670"]
    MEM["更新 sessions[session_id] 滑动记忆 (最多6轮) -> yield event: done · L672-L683"]

    START --> WARM --> PLAN --> Y_PLAN --> FORK
    FORK --> T1 & T2 & T3
    T1 & T2 & T3 -->|"持续 queue.put()"| Q_LOOP
    Q_LOOP -->|"普通事件"| Y_ITEM --> Q_LOOP
    Q_LOOP -->|"全部完成哨兵"| SYNTH --> MEM
```

</details>

---

### 3. 三大 MCP 插件查询本地 MySQL 与多路数据拼接全景图

![NexusFlow 三大MCP插件数据查询与多路拼接全景图](./assets/data_pipeline_and_sse_assembly.svg)

---

## 三、分步逐行代码走读（针对深圳区域履约延迟与应急调拨指令）

### 第 1 步：MCP 总线预热握手与 Supervisor 结合会话记忆拆解任务（`backend/app.py` `L601-L625`）
1. 请求进入 `chat_stream`（`L808-L813`），提取 `question` 和 `session_id` 后调用 `orchestrator.run_stream()`（`L601`）。
2. **`L602` 预热 MCP 总线 `await self.mcp_hub.warm_up()`**（跳转到 `mcp_hub.py` `L183-L189`）：
   - 遍历已注册的 3 个 MCP Server；当遍历到 `mcp-ops-stdio` 时，`StdioMCPClientConnection._ensure_started()`（`mcp_hub.py` `L96-L108`）通过 `asyncio.create_subprocess_exec` 真实拉起 `ops_stdio_server.py` 独立子进程，并通过 `stdin/stdout` 管道发送第一帧 `{"jsonrpc": "2.0", "id": 1, "method": "initialize", ...}` 完成标准 MCP 协议握手，同时调用 `tools/list` 建立 `工具名 -> server_id` 的全局路由字典 `self._tool_to_server`。
3. **`L603-L607` Supervisor JSON 路由规划**：
   - 取出当前 `session_id` 的对话记忆列表 `history`，取最近 3 轮摘要拼入 `_plan_route(question, history)`（`L448-L486`）；
   - 开启 `json_mode=True` 让大模型输出结构化派单 JSON。本例提问同时横跨“履约延迟与库存缺口（查数）”、“公司 SOP（查制度）”与“应急调拨审批预案（提动作）”，因此 `assignments` 同时分配给 `data_analyst`、`knowledge_rag`、`ops_executor` 三位专职专家。
4. **`L609-L624` 推送 `event: plan`**：前端收到后立即点亮顶部的多智能体协同拓扑连线图。

---

### 第 2 步：为什么要用 `asyncio.Queue` + `asyncio.gather` 并发扇入推流？（`backend/app.py` `L627-L648`）
这是多智能体实时流式工程中最核心的异步模式：
```python
queue: asyncio.Queue = asyncio.Queue()
tasks = [
    asyncio.create_task(self._run_specialist(a["agent"], a["task"], question, queue))
    for a in assignments
]

async def _wait_all():
    results = await asyncio.gather(*tasks, return_exceptions=True)
    await queue.put({"event": "_all_agents_finished", "results": results})

waiter = asyncio.create_task(_wait_all())
while True:
    item = await queue.get()
    if item.get("event") == "_all_agents_finished":
        ...
        break
    yield item
```
- **如果直接写 `results = await asyncio.gather(*tasks)` 会怎样？** 主生成器会被卡死在 `gather` 那一行，前端白屏干等 8~10 秒，直到最慢的那个 Agent 彻底结束才能一次性刷出界面。
- **用 `asyncio.Queue` 扇入的妙处**：3 个子 Agent 在后台并行跑，谁先查完一条 MySQL SQL 或读回一条 SOP 往 `queue.put(...)` 里塞一帧，主循环 `await queue.get()` **毫秒级就立刻 `yield` 刷给前端浏览器**！图表、制度卡片、审批单在屏幕上此起彼伏实时弹出。

---

### 第 3 步：专职子 Agent 内部的最小权限切片、零 `if/elif` 分发与数据拼接（`L487-L599`）
在每个并发执行的 `_run_specialist()` 内部：
1. **Scoped 最小权限切片（`L496`）**：
   `scoped_tools = await self.mcp_hub.get_scoped_openai_tools(profile["allowed_servers"])`
   - `data_analyst` 只拿到 `mcp-erp-mysql` 的 2 个只读工具（**它连提审批或改库存的工具存在都不知道，从根源上杜绝越权幻觉**）。
2. **零 `if/elif` 字典路由调用（`L546`）**：
   `mcp_res = await self.mcp_hub.call_tool(tc.name, args)` —— 新增第 10 个 MCP 工具时，`NexusOrchestrator` 里一行 `if/elif` 都不用改！
3. **三路返回数据的特征识别与双通道拼接（`L566-L595`）**：
   - **当 `DataAnalyst` 调 `query_erp_sql` 时**：底层 `db_mysql.py`（`L144-L154`）执行 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY` 查询本地 MySQL `warehouse_inventory` 表（并用 `normalize_row` 把 MySQL `Decimal` / `datetime` 转为可 JSON 序列化类型），返回带 `"chart"` 的字典 → `L568` 立即往 `event_queue` 推 `sql_result` 画柱状图，`L569` 把前 6 行核心数字摘录进 `collected_notes`，`L595` 用 `json.dumps` 回填该子 Agent 的 `messages`。
   - **当 `KnowledgeRAG` 调 `search_enterprise_sop` 时**：从本地 MySQL `sop_documents` 表混合检索命中 `[DOC-01]`（缺口 >30% 可紧急调拨，>50 台需人工审批）→ `L578` 推 `rag_citations` 事件，`L580` 拼入 `collected_notes`。
   - **当 `OpsExecutor` 调 `propose_ops_action` 时**：`mcp_hub.py`（`L109-L125`）把请求编码为一行 JSON-RPC 2.0 报文写入 `ops_stdio_server.py` 子进程的 `stdin`；子进程（`ops_stdio_server.py` `L164-L194`）直连本地 MySQL 向 `hitl_approvals` 表执行 `INSERT ... VALUES ('ACT-xxxx', 'emergency_transfer', '深圳南山核心仓', 80, ..., 'PENDING', ...)` 并经 `stdout` 返回 → 主进程在 `L583` 推 `hitl_proposal` 事件，前端立刻弹出红色待审批卡片！

---

### 第 4 步：首席合成官流式汇总 + 人工点击【批准执行】真实改本地 MySQL 库存（`L650-L724`）
1. **流式合成高管简报（`L651-L683`）**：收到 `_all_agents_finished` 哨兵后，把 3 位专家返回的精炼结论 `specialist_reports` 用 `"\n\n".join(...)` 拼入 `synth_messages`（`L662`），调用 `self.client.stream_text()` 逐字推送 `SSE [token]`，并将本轮问答摘要存入 `self.sessions[session_id]`（保留最近 6 轮，`L672-L674`）。
2. **HITL 人工审批真实写库闭环（`L790-L796` -> `L697-L724`）**：
   当你在前端右侧点击待审批卡片的 **【批准执行】** 时，请求 `POST /api/hitl/decide` 进入 `decide_hitl_approval()`：
   ```python
   with mysql_cursor(readonly=False) as cur:
       ...
       cur.execute("UPDATE hitl_approvals SET status = %s, decided_at = %s WHERE id = %s", (norm, decided_at, action_id))
       if norm == "APPROVED" and row["action_type"] == "emergency_transfer":
           qty = int(row["amount_or_qty"])
           cur.execute("UPDATE warehouse_inventory SET stock_qty = stock_qty + %s WHERE city = '深圳' AND id = 2", (qty,))
   ```
   此时切到本地 **DBeaver** 刷新 `nexus_enterprise.warehouse_inventory` 表，就能亲眼看到深圳南山仓的 `stock_qty` 从 `18` 台真实变更为了 `98` 台！

---

## 四、三层分级上下文隔离架构与内存演变图解

为什么企业级多智能体系统**不能**把所有子 Agent 的建表 DDL、几十行 SQL JSON 和 SOP 全文塞进同一个大 `messages` 数组？看下面这张三层上下文生命周期图就全明白了：

![NexusFlow 三层分级上下文隔离架构图解](./assets/memory_context_evolution.svg)

```text
【第 1 层：Supervisor 路由规划 messages (L450)】—— 用完即毁，仅 2 条：
  [0] system | "你是 NexusFlow 多智能体总控路由器...严格输出 JSON {reasoning, assignments}"
  [1] user   | "【近期会话上下文】Q:... A:...\n【当前用户新诉求】全面排查深圳区域履约延迟与库存缺口..."

【第 2 层：3 个并发子 Agent 各自私有 messages (L522)】—— 互不干扰，函数返回即释放重型 DDL/JSON：
  ├─ DataAnalyst  messages: [system, user] -> [+assistant(inspect), +tool(MySQL 4表DDL)] -> [+assistant(query_sql), +tool(行数据)]
  ├─ KnowledgeRAG messages: [system, user] -> [+assistant(search_sop), +tool([DOC-01] & [DOC-02] 原文)]
  └─ OpsExecutor  messages: [system, user] -> [+assistant(check_weather), +tool(台风延误8.5h)] -> [+assistant(propose), +tool(ACT-xxxx)]
  👉 每个子 Agent 结束时只把浓缩后的 `summary + collected_notes` 字符串返回给主协程！

【第 3 层：Chief Synthesizer 汇总 synth_messages (L652)】—— 干净高信噪比的 2 条消息喂给 stream_text()：
  [0] system | "你是 NexusFlow 首席运营决策官，整合各专职 Agent 实测数据、保留 [DOC-xx] 角标与审批单号..."
  [1] user   | "用户诉求：...\n\n各专职 Agent 实测汇总：\n【ERP数据分析专家】...\n【企业制度知识专家】...\n【供应链运维执行官】..."
```

---

## 五、补充：MCP 服务在线热插拔降级分支是怎么工作的？

- **触发方式**：你在前端左侧「MCP 插件管理矩阵」点击开关把 `mcp-ops-stdio`（供应链执行子进程）关掉，前端调用 `POST /api/mcp/toggle`（`L780-L788` -> `mcp_hub.py` `L191-L196`），将该 Server 的 `srv.enabled` 设为 `False`。
- **代码优雅降级走向**：当你再次发送同样的高管指令时，Supervisor 依然会把应急预案任务派给 `ops_executor`；但进入 `_run_specialist()` 后，`L496` `get_scoped_openai_tools(["mcp-ops-stdio"])` 会检查 `srv.enabled` 并返回空列表 `[]`！代码随即命中 `L512-L520` 保护分支：
  ```python
  if not scoped_tools:
      msg = f"该专家依赖的 MCP Server ({', '.join(profile['allowed_servers'])}) 已被管理员热插拔禁用，跳过执行。"
      await event_queue.put({"event": "agent_done", "data": {"agent_id": agent_id, "status": "disabled", "summary": msg}})
      return f"【{profile['name']}】{msg}"
  ```
  **整个系统零报错、零崩溃**——数据分析专家和知识专家照常出图表、查制度，首席合成官会在最终简报里如实提示“供应链执行插件当前处于管理员禁用状态，建议手动提单”。
