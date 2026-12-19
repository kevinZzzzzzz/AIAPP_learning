# 🔍 DataPulse BI 后端 SSE 请求执行全链路与代码逐行走读

本文档以你在前端输入真实问题：
> **「2026年6月到11月每个月的实际成交总额（排除退款）趋势如何？」**

为例，完整拆解当浏览器发出 `POST /api/query_stream` 请求后，后端从接收字节流到最终关闭连接，到底依次执行了哪些函数、走了哪些分支、`messages` 上下文数组在内存里是如何一步步变化的，并精确标注每一处源码所在的文件与行号。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **HTTP/SSE 底层网关** | `common/web_server.py` `L55-L170` | `MiniApp.handle_client` | 解析 TCP 请求体、下发 `text/event-stream` 响应头、把业务层 `yield` 的字典编码为标准 SSE 帧刷给浏览器 |
| **路由入口挂载** | `01_nl2sql_bi_copilot/backend/app.py` `L650-L669` | `build_web_app` / `query_stream` | 注册 `POST /api/query_stream` 路由，提取 `payload["question"]` 并透传 `agent.run_stream` |
| **Agent 主循环引擎** | `01_nl2sql_bi_copilot/backend/app.py` `L487-L624` | `DataPulseAgent.run_stream` | **核心大脑**：维护 `messages` 上下文、最多循环 6 步调度工具、触发 SQL 自愈与最终流式总结 |
| **工具定义与系统提示词** | `01_nl2sql_bi_copilot/backend/app.py` `L353-L431` | `BI_TOOLS` / `SYSTEM_PROMPT` | 声明 3 个工具的 JSON Schema（`inspect_database_schema`、`execute_bi_sql`、`get_weather`）及分析师准则 |
| **表结构只读探查** | `01_nl2sql_bi_copilot/backend/app.py` `L189-L205` | `get_schema_summary` | 用 `mode=ro` 只读打开 `ecommerce_bi.db`，读取 4 张表 `CREATE TABLE` DDL 与每表 2 行真实采样 |
| **SQL 双重安全执行器** | `01_nl2sql_bi_copilot/backend/app.py` `L173-L186`、`L208-L223` | `validate_readonly_sql` / `execute_readonly_query` | 第一关词法正则拦截写操作/多语句；第二关物理只读连接执行 SQL 并返回行列字典 |
| **大模型通信客户端** | `common/llm_client.py` `L186-L234`、`L236-L323` | `DeepSeekClient.chat` / `stream_text` | `chat()` 负责非流式 Function Calling 决策；`stream_text()` 负责最后商业简报的 `stream=True` 逐字流式生成 |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. 跨模块调用泳道时序图（从收到请求到关闭 SSE 连接）

![DataPulse BI POST+SSE 全链路大字版高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（已配置 22px 大字号与紧凑防缩放布局）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 160, 'messageMargin': 48, 'boxMargin': 12}}}%%
sequenceDiagram
    autonumber
    participant FE as React前端(:8881)
    participant WS as MiniApp网关
    participant Agent as DataPulseAgent
    participant LLM as DeepSeek模型
    participant DB as SQLite只读库

    FE->>WS: POST /api/query_stream (6-11月成交趋势)
    WS-->>FE: HTTP 200 text/event-stream (L118)
    WS->>Agent: agent.run_stream(question) (L666)
    Agent-->>FE: SSE [status] 连接模型中 (L503)

    Note over Agent,DB: 第 1 轮 (step_idx=0)：探查数据库表结构
    Agent->>LLM: client.chat(messages[2条], BI_TOOLS) (L506)
    LLM-->>Agent: tool_calls: inspect_database_schema()
    Agent-->>FE: SSE [step] Step 1 探查表结构 (L521)
    Agent->>DB: get_schema_summary() mode=ro (L189)
    DB-->>Agent: 返回 4 张表 DDL -> messages 变 4 条 (L524)

    Note over Agent,DB: 第 2 轮 (step_idx=1)：执行 SQL 并秒画折线图
    Agent->>LLM: client.chat(messages[4条], BI_TOOLS) (L506)
    LLM-->>Agent: tool_calls: execute_bi_sql(chart="line")
    Agent-->>FE: SSE [step] Step 2 展示 SQL 源码 (L554)
    Agent->>DB: 词法护栏(L173) + mode=ro 查询(L208)
    DB-->>Agent: 返回 6 个月数据 -> messages 变 6 条 (L584)
    Agent-->>FE: SSE [sql_result] 立刻渲染折线图 (L569)

    Note over Agent,LLM: 流式收尾 (L595-L606)：逐字输出商业报告
    Agent-->>FE: SSE [status] 正在流式生成报告 (L596)
    Agent->>LLM: stream_text(messages[7条], stream=True) (L603)
    loop 逐字流式吐出
        LLM-->>Agent: 增量片段 piece (L293)
        Agent-->>FE: SSE [token] 打字机输出 (L604)
    end
    Agent-->>FE: SSE [done] 完成并关闭连接 (L605)
```

</details>

---

### 2. `app.py` 内部 `run_stream()` 控制流逻辑图（含异常自愈与天气分支）

![app.py run_stream 核心分支与自愈控制流图](./assets/run_stream_control_flow.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版控制流图（20px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '20px'}}}%%
flowchart TD
    START(["进入 run_stream(question) · L493"])
    INIT["初始化 messages[2条] + weather_requested=False · L494-L501"]
    Y_STATUS1["yield event: status · L503"]

    LOOP_START{"for step_idx in range(6) · L505"}
    CALL_CHAT["client.chat(messages, BI_TOOLS) · L506"]
    HAS_TC{"resp.tool_calls 为空? · L507"}

    DIRECT_TOKEN["切片 yield token -> yield done 并 return · L509-L514"]
    APPEND_ASST["追加 assistant(tool_calls) · L516"]
    WHICH_TOOL{"判断 tc.name · L518"}

    T1["inspect_database_schema (L520) · 查 DDL 写回 messages"]
    T2["get_weather (L526) · 查实时天气写回 messages"]
    T3["execute_bi_sql (L552) · 双重只读执行 SQL"]

    SQL_OK{"exec_res['ok'] ? · L564"}
    SQL_ERR["自愈分支 (L607) · yield sql_error + 报错回流下轮重写"]
    SQL_SUCC["成功分支 (L565) · yield sql_result 秒画折线图"]
    CAN_FINISH{"无需继续查天气? · L595"}
    SUMMARY_STREAM["stream_text 流式 yield token -> yield done · L596-L606"]

    START --> INIT --> Y_STATUS1 --> LOOP_START
    LOOP_START --> CALL_CHAT --> HAS_TC
    HAS_TC -->|"是"| DIRECT_TOKEN
    HAS_TC -->|"否"| APPEND_ASST --> WHICH_TOOL

    WHICH_TOOL -->|"查表结构"| T1 --> LOOP_START
    WHICH_TOOL -->|"查天气"| T2 --> LOOP_START
    WHICH_TOOL -->|"执行SQL"| T3 --> SQL_OK

    SQL_OK -->|"失败"| SQL_ERR --> LOOP_START
    SQL_OK -->|"成功"| SQL_SUCC --> CAN_FINISH
    CAN_FINISH -->|"还需查天气"| LOOP_START
    CAN_FINISH -->|"直接收尾"| SUMMARY_STREAM
```

</details>

---

## 三、分步逐行代码走读（针对本例提问）

下面按时间先后顺序，带你逐段看清代码是怎么一行行往下跑的：

### 第 1 步：网络层接收 POST 请求并开启 SSE 通道
1. **前端请求到达后端**：`common/web_server.py` 的 `handle_client`（`L55-L106`）读取 HTTP 请求行 `POST /api/query_stream HTTP/1.1`，并按 `Content-Length` 解析出 JSON 字典：
   ```python
   payload = {"question": "2026年6月到11月每个月的实际成交总额（排除退款）趋势如何？"}
   ```
2. **发送 SSE 响应头保持长连接**（`common/web_server.py` `L117-L126`）：
   命中 `("POST", "/api/query_stream") in self.sse_routes`，立即向 Socket 写入 `Content-Type: text/event-stream; charset=utf-8` 响应头并 `await writer.drain()`。此时浏览器已经收到 HTTP 200，连接保持打开等待后续事件帧。
3. **转交业务路由函数**（`backend/app.py` `L662-L667`）：
   ```python
   @app.sse("/api/query_stream", method="POST")
   async def query_stream(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
       question = str(payload.get("question") or "统计各城市的累计成交总额排名")
       async for evt in agent.run_stream(question):
           yield evt
   ```
   > **关键理解**：`agent.run_stream` 每 `yield` 一个字典，`web_server.py` 的 `L130-L135` 就会立刻把它转成 `event: <类型>\ndata: <JSON>\n\n` 字符串刷给前端，**不是等整个函数跑完才一起返回**。

---

### 第 2 步：初始化 Agent 上下文与判定标志位（`backend/app.py` `L493-L503`）
进入 `DataPulseAgent.run_stream(question)`：
1. **构建初始 `messages`**（`L494-L497`）：放入 `SYSTEM_PROMPT`（`L420-L431`，内置了“先查表结构”、“统计成交额默认加 `WHERE o.status = 'completed'`”、“趋势选 `line`”等业务铁律）和用户的提问。
2. **预判是否涉及天气多跳**（`L498-L501`）：
   检查提问中是否包含 `("天气", "气温", "温度", "下雨", "降雨", "风力", "weather")`。本例问题只问了月度成交额趋势，所以 **`weather_requested = False`**。
3. **发出第 1 帧 SSE 事件**（`L503`）：
   `yield {"event": "status", "data": {"message": "正在连接 deepseek-flash 分析问题..."}}`。

---

### 第 3 步：Agent 第 1 轮循环（`step_idx = 0`）—— 自动探查表结构（`backend/app.py` `L505-L525`）
1. **第 1 次调用大模型**（`L506`）：
   `resp = await self.client.chat(messages=messages, tools=BI_TOOLS, temperature=0.1)`
   - 底层跳转到 `common/llm_client.py` `L186-L234`：通过 `asyncio.to_thread(self._sync_post_json, payload)` 在后台线程发起 HTTPS 请求（不阻塞主事件循环；若网关提示 `deepseek-flash` 不存在，会在 `L171-L183` 自动无感切换为 `deepseek-chat` 重试）。
   - 大模型看到 `BI_TOOLS` 里有 `inspect_database_schema`，且当前还不知道数据库有哪些字段，于是返回工具调用指令：
     `tc.name = "inspect_database_schema"`, `tc.arguments = {}`。
2. **记录模型调用意图**（`L516`）：
   `messages.append(resp.to_assistant_message())` —— 把模型刚才的 `tool_calls` 请求存进对话历史。
3. **执行表结构探查**（`L520-L524`）：
   - `L521`：**发出第 2 帧 SSE 事件** `event: step`（前端左侧面板立刻多出一条 `Step 1 · 探查电商数据库表结构与字段关系`）。
   - `L522`：调用 `get_schema_summary()`（跳到 `app.py` `L189-L205`）：
     以 `file:.../ecommerce_bi.db?mode=ro` 只读方式连上 SQLite，查出 `customers`、`order_items`、`orders`、`products` 四张表的建表语句及每张表前 2 行真实数据。模型籍此精确获知：
     - 订单表名叫 `orders`
     - 月份字段叫 `order_month`（格式 `'2026-06'`）
     - 状态字段叫 `status`（已完成为 `'completed'`，退款为 `'refunded'`）
     - 金额字段叫 `total_amount`
   - `L524`：把这段表结构文本包装成 `{"role": "tool", "tool_call_id": tc.id, "content": schema_text}` 塞入 `messages`。

---

### 第 4 步：Agent 第 2 轮循环（`step_idx = 1`）—— 生成 SQL、安全校验与推送图表（`backend/app.py` `L505-L593`）
1. **第 2 次调用大模型**（`L506`）：
   带着包含真实表结构的 4 条 `messages` 再次调用 `self.client.chat(...)`。
   这一次模型已经胸有成竹，返回对 `execute_bi_sql` 的调用请求，参数如下：
   - `sql`: `"SELECT order_month AS month, ROUND(SUM(total_amount), 2) AS revenue FROM orders WHERE status = 'completed' AND order_month BETWEEN '2026-06' AND '2026-11' GROUP BY order_month ORDER BY order_month"`
   - `chart_type`: `"line"`（因为你问的是“趋势如何”，匹配准则中的“趋势选 line”）
   - `chart_title`: `"2026年6-11月实际成交总额趋势 (元)"`
   - `x_key`: `"month"`，`y_key`: `"revenue"`
2. **推送 SQL 轨迹卡片**（`L552-L562`）：
   进入 `elif tc.name == "execute_bi_sql":`，**发出第 3 帧 SSE 事件** `event: step`（附带 `sql` 字段，前端左侧立即展示高亮的 SQL 语句）。
3. **穿过双重安全防线执行 SQL**（`L563` -> `L208-L223`）：
   调用 `execute_readonly_query(sql_str)`：
   - **第一关（`L210` -> `validate_readonly_sql` `L173-L186`）**：剥离末尾分号 → 检查中间不含 `;`（禁多语句拼接）→ 检查首词必须是 `SELECT` 或 `WITH` → 正则扫描不含 `DROP/DELETE/UPDATE/INSERT/PRAGMA` 等高危词。
   - **第二关（`L211-L218`）**：使用 `sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)` 物理只读文件句柄执行 SQL，最多取 50 行，查出 `2026-06` 到 `2026-11` 共 6 行月度营收数据，返回 `{"ok": True, "columns": ["month", "revenue"], "rows": [...]}`。
4. **立刻下发图表数据（不等文字生成！）**（`L564-L582`）：
   **发出第 4 帧 SSE 事件** `event: sql_result`，把 6 行真实数据和 `chart` 折线图配置推给前端。**前端收到这一帧立刻渲染出 Canvas 折线图与明细表格**，用户无需干等后面的长篇文字分析。
5. **将真实查询结果写回上下文**（`L584-L593`）：
   把 `{"columns": cols, "rows": rows[:30], "total_rows": 6}` 序列化为 JSON，作为 `role: "tool"` 追加进 `messages`。

---

### 第 5 步：流式输出商业归因简报并结束连接（`backend/app.py` `L595-L606`）
1. **判断是否直接收尾总结**（`L595`）：
   ```python
   if tc == resp.tool_calls[-1] and (not weather_requested or weather_called):
   ```
   本例中 `weather_requested` 是 `False`，条件为 `True`！代码**不再绕回第 3 轮非流式 `for` 循环**，而是直接在当前分支发起流式总结（这一设计直接省掉了一次非流式等待，让文字报告更快开始蹦字）。
2. **更新状态提示**（`L596`）：
   **发出第 5 帧 SSE 事件** `event: status` -> `"数据查询完毕，正在流式生成商业归因报告..."`。
3. **第 3 次调用大模型（真流式 `stream_text`）**（`L597-L604`）：
   - 在 `messages` 末尾临时拼上一句总结提示词构成 `summary_messages`（`L602`）；
   - 调用 `self.client.stream_text(summary_messages, temperature=0.3)`（对应 `common/llm_client.py` `L236-L323`）：底层携带 `"stream": True` 请求大模型，每解析出一小块 `delta.content`，`L604` 就立刻执行：
     `yield {"event": "token", "data": {"text": piece}}`
     前端 `Home/index.tsx` 收到一连串 `token` 事件，不断拼接到 `insightMd` 状态上，呈现实时打字机效果。
4. **发送完成信号并退出**（`L605-L606`）：
   **发出最后 1 帧 SSE 事件** `event: done` -> `{"model": self.client.active_model}`，紧接着 `return` 结束生成器，`web_server.py` 在 `finally`（`L165-L170`）关闭连接。

---

## 四、内存中 `messages` 数组在全过程中的演变快照

理解 Agent Function Calling 最核心的就是看懂 `messages` 数组在每一轮是怎么增长的。在你的这次提问中，`messages` 共经历了如下 4 步演变：

![内存中 messages 上下文数组在 4 个阶段的增长图解](./assets/messages_memory_evolution.svg)

```text
【刚进入 run_stream 时 (L494)】共 2 条：
  [0] role="system"    | content="你是 DataPulse 企业级商业智能（ChatBI）首席数据分析师..."
  [1] role="user"      | content="2026年6月到11月每个月的实际成交总额（排除退款）趋势如何？"

【Step 0 查完表结构后 (L516, L524)】变为 4 条：
  [2] role="assistant" | content="", tool_calls=[{id: "call_1", name: "inspect_database_schema", arguments: "{}"}]
  [3] role="tool"      | tool_call_id="call_1", content="表 customers: CREATE TABLE...\n表 orders: CREATE TABLE orders (id..., order_month..., status..., total_amount...)..."

【Step 1 查完 SQL 后 (L516, L584)】变为 6 条：
  [4] role="assistant" | content="", tool_calls=[{id: "call_2", name: "execute_bi_sql", arguments: "{\"sql\":\"SELECT order_month...\",\"chart_type\":\"line\"...}"}]
  [5] role="tool"      | tool_call_id="call_2", content="{\"columns\": [\"month\", \"revenue\"], \"rows\": [{\"month\": \"2026-06\", \"revenue\": ...}, ...], \"total_rows\": 6}"

【流式生成最终商业报告时 (L602 summary_messages)】共 7 条发给 stream_text()：
  [6] role="user"      | content="请基于以上真实 SQL 查询结果，用 Markdown 输出简洁专业的商业洞察报告（包含核心指标、归因分析与可执行建议）。"
```

---

## 五、补充：另外两条特殊分支是什么时候触发的？

1. **SQL 错误自愈分支（`backend/app.py` `L607-L619`）**
   - **触发条件**：如果模型在 Step 1 把字段写错了（比如把 `total_amount` 写成了 `amount`），或者用户故意诱导执行 `DROP TABLE orders`，`execute_readonly_query` 会返回 `{"ok": False, "error": "..."}`。
   - **代码走向**：进入 `else:`（`L607`），向前端 `yield` 一帧 `event: sql_error`（前端左侧渲染红色护栏拦截/自愈卡片），然后往 `messages` 追加 `"SQL 执行失败: ... 请检查表名/列名并修正 SQL 重试"`，**不执行 `return`**，自动进入下一轮 `step_idx = 2` 让大模型重新写一条正确的 SQL。
2. **业务数据 + 天气多跳联动分支（`backend/app.py` `L526-L550` & `L595`）**
   - **触发条件**：如果你问的是 *“成交额第一的城市是哪个？顺便查下它今天天气怎么样”*，开头 `L498` 会算出 `weather_requested = True`。
   - **代码走向**：当 Step 1 执行完 `execute_bi_sql` 查出榜首城市后，走到 `L595` 时因为 `weather_called` 还是 `False`，**不会提前进入总结 `return`**，而是继续进入下一轮 `step_idx = 2`；大模型看到榜首城市是深圳，就会调用 `get_weather(city="深圳")` 走 `L526-L550`（把 `weather_called` 置为 `True`），最后再汇总输出融合了销售额与实时天气的完整报告。
