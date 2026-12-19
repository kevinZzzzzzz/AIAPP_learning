# 🔍 OpsMind (项目二) 后端 SSE 请求执行全链路与代码逐行走读

本文档以客服工作台中最经典的跨文档权益核验提问：
> **「我是王哲，订单 ORD-20261110 买了 22 天了，推理盒子现在降价了，我还能申请价保退差价吗？如果可以请帮我直接建工单！」**

为例，完整拆解当浏览器向 `02_hybrid_rag_ops_desk/backend/app.py` 发出 `POST /api/chat_stream` 请求后，后端如何完成 **BM25 + TF-IDF 向量 RRF 混合检索**、**跨文档发现黑金会员 30 天隐藏权益**、**核实订单实付差价** 并 **真实写入 SQLite 售后工单表** 的每一步代码逻辑与精确行号。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **HTTP/SSE 网关层** | `common/web_server.py` `L117-L140` | `MiniApp.handle_client` | 建立 `text/event-stream` 长连接，将 `yield` 出的字典实时编码为 SSE 帧刷给前端 |
| **路由挂载入口** | `02_hybrid_rag_ops_desk/backend/app.py` `L511-L538` | `build_web_app` / `chat_stream` | 暴露 `/api/state`、`/api/add_doc`（在线热更新制度）与 `/api/chat_stream` 流式入口 |
| **混合检索引擎** | `02_hybrid_rag_ops_desk/backend/app.py` `L85-L205` | `tokenize_mixed` / `HybridRAGEngine` | 中英 Bi-gram 分词、BM25 打分（`L153`）、TF-IDF 余弦相似度（`L169`）与 RRF 倒数排名融合（`L186`） |
| **订单与工单数据库层** | `02_hybrid_rag_ops_desk/backend/app.py` `L210-L300` | `query_order_db` / `create_ticket_db` | 查询 `customer_orders` 核验客户等级与购买天数；向 `support_tickets` 插入 `P0/P1` 售后工单 |
| **工具与 SOP 铁律定义** | `02_hybrid_rag_ops_desk/backend/app.py` `L305-L375` | `OPS_TOOLS` / `OPS_SYSTEM_PROMPT` | 声明 3 个业务工具 Schema，规定“先查制度 → 再核订单 → 符合条件才建单 + 强制标 `[SOP#]` 角标” |
| **客服 Agent 主循环** | `02_hybrid_rag_ops_desk/backend/app.py` `L423-L485` | `OpsMindWorkspace.handle_chat_stream` | 最多 5 轮 Tool Calling 循环，依次推送 `rag_hits` → `tool_call` → `ticket_created` → `token` → `done` |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. 跨模块调用泳道时序图（从客户提问到 P0 工单落库）

![OpsMind POST+SSE 全链路大字版高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（22px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 160, 'messageMargin': 46}}}%%
sequenceDiagram
    autonumber
    participant FE as React工作台(:8882)
    participant Agent as OpsMindWorkspace
    participant RAG as HybridRAGEngine
    participant LLM as DeepSeek模型
    participant DB as SQLite订单工单库

    FE->>Agent: POST /api/chat_stream (ORD-20261110 买了22天退差价)
    Note over Agent,LLM: 第 1 轮 (round_idx=0)：并行查 SOP 政策 + 查订单详情
    Agent->>LLM: client.chat(messages[2条], OPS_TOOLS) (L438)
    LLM-->>Agent: tool_calls: [search_sop_knowledge, get_order_detail]
    Agent->>RAG: rag.search(query, top_k=4) (L453)
    RAG-->>Agent: RRF 命中 SOP-01#P2 与 SOP-03#P2
    Agent-->>FE: SSE [rag_hits] 右侧渲染命中制度卡片 (L454)
    Agent->>DB: query_order_db("ORD-20261110") (L463)
    DB-->>Agent: 返回 王哲 / VIP黑金 / 22天 / 差价400元
    Agent-->>FE: SSE [tool_call] 展示订单核验结果 (L464)

    Note over Agent,DB: 第 2 轮 (round_idx=1)：核准黑金30天价保并写库建 P0 工单
    Agent->>LLM: client.chat(messages[5条], OPS_TOOLS) (L438)
    LLM-->>Agent: tool_calls: [create_support_ticket(priority="P0", refund=400)]
    Agent->>DB: create_ticket_db() INSERT 写入 support_tickets (L468)
    DB-->>Agent: 返回新工单号 TK-xxxx
    Agent-->>FE: SSE [ticket_created] 工单表实时新增 P0 工单 (L475)

    Note over Agent,FE: 第 3 轮 (round_idx=2)：流式输出带 [SOP#] 角标回执
    Agent->>LLM: client.chat(messages[7条], OPS_TOOLS) (L438)
    LLM-->>Agent: 返回带 [SOP-01#P2] 角标的办理结果文本
    Agent-->>FE: 切片 yield SSE [token] + SSE [done] (L441-L445)
```

</details>

---

### 2. Hybrid RAG 双路融合算法与防资损判定逻辑图

![Hybrid RAG 算法与防资损工单决策图](./assets/control_and_state_flow.svg)

---

## 三、分步逐行代码走读（针对王哲 `ORD-20261110` 提问）

### 第 1 步：服务预热阶段做了什么？（`backend/app.py` `L424-L429`）
在后端刚启动调用 `build_web_app()`（`L513`）创建 `OpsMindWorkspace` 时，构造函数已经完成了两件大事：
1. `init_ops_db()`（`L210-L251`）：在 `opsmind_desk.db` 中建好 `customer_orders` 和 `support_tickets` 两张表，并灌入 4 条典型测试订单（其中 `ORD-20261110` 属于 `王哲`，等级为 `VIP黑金会员`，实付 `4999.0`，商城现价 `4599.0`，下单 `22` 天）。
2. `self.rag.add_document(...)`（`L427-L428` -> `L108-L144`）：把 4 篇官方 SOP 按换行切分为独立段落（如 `SOP-01#P2`、`SOP-03#P2`），并预计算好所有切片的 **BM25 文档词频 `self.df`** 与 **L2 归一化 Bi-gram TF-IDF 向量 `self.tfidf_vecs`**。

---

### 第 2 步：进入 `handle_chat_stream` 第 1 轮循环（`round_idx = 0`）—— 双工具联合取证（`L431-L466`）
1. 请求从 `chat_stream`（`L532-L536`）进入 `ws.handle_chat_stream(msg)`（`L431`），初始化 `[system, user]` 2 条消息。
2. **`L438` 第 1 次请求大模型**：`resp = await self.client.chat(messages=messages, tools=OPS_TOOLS, temperature=0.1)`。
   - 根据 `OPS_SYSTEM_PROMPT`（`L369-L370`）的铁律 1 和铁律 2，大模型在**同一次响应中直接返回 2 个并行的 `tool_calls`**：
     - `tc[0]`: `search_sop_knowledge(query="价保退差价规则 22天")`
     - `tc[1]`: `get_order_detail(order_id="ORD-20261110")`
3. **执行工具 1 —— Hybrid RAG 混合检索（`L451-L459`）**：
   - 调用 `self.rag.search(q, top_k=4)`（跳转到 `L145-L205`）：
     - `L153-L167` 计算 **BM25 稀疏得分**；
     - `L170-L184` 计算 **Bi-gram TF-IDF 余弦相似度**；
     - `L187-L196` 用 **RRF 公式 `1/(60 + rank_bm25) + 1/(60 + rank_vec)`** 融合排序，同时把 `SOP-01#P2`（常规 15 天价保 + 差价公式 + 黑金延至 30 天）和 `SOP-03#P2`（VIP 黑金工单标为 P0）召回到 Top-4！
   - **`L454` 第 1 次 `yield`**：推送 `event: rag_hits`，前端右侧立刻弹出命中的原文切片卡片与融合分数。
   - `L459` 将切片原文追加进 `messages`（第 1 条 `tool` 消息）。
4. **执行工具 2 —— 查询订单实测数据（`L461-L465`）**：
   - 调用 `query_order_db("ORD-20261110")`（`L254-L261`），查出 `vip_tier="VIP黑金会员"`, `paid_unit_price=4999.0`, `current_mall_price=4599.0`, `quantity=1`, `days_since_order=22`。
   - **`L464` 第 2 次 `yield`**：推送 `event: tool_call`，前端展示订单核验详情。
   - `L465` 将订单 JSON 追加进 `messages`（第 2 条 `tool` 消息，**此时 `messages` 共 5 条**）。

---

### 第 3 步：第 2 轮循环（`round_idx = 1`）—— 交叉推理隐藏权益并写库建单（`L437-L477`）
1. **`L438` 第 2 次请求大模型**：此时大模型同时看到了 SOP 原文和王哲的订单详情，完成关键业务推理：
   - 虽然买了 `22` 天超过了普通会员 `15` 天价保期，但王哲是 **`VIP黑金会员`**，匹配 `[SOP-01#P2]` 与 `[SOP-03#P2]` 的 **30 天延长价保期**（`22 <= 30`，符合资格！）；
   - 退差价金额 = `(4999.0 - 4599.0) * 1 = 400.0` 元；
   - 黑金会员优先级必须定为 **`P0`**。
   于是模型返回 `tool_calls: [create_support_ticket(order_id="ORD-20261110", ticket_type="price_protect", priority="P0", refund_amount=400, ...)]`。
2. **真实写入 SQLite 工单表（`L467-L476` -> `L264-L291`）**：
   - `create_ticket_db()` 生成工单号（如 `TK-1219-101`），执行 `INSERT INTO support_tickets VALUES (...)` 并 `conn.commit()` 落盘。
   - **`L475` 第 3 次 `yield`**：推送 `event: ticket_created`，前端右侧工单表立刻多出一条高亮的 `P0` 待执行工单！
   - `L476` 将工单回执 JSON 追加进 `messages`（**此时 `messages` 共 7 条**）。

---

### 第 4 步：第 3 轮循环（`round_idx = 2`）—— 生成带可点击 `[SOP#]` 角标的回复（`L438-L445`）
1. **`L438` 第 3 次请求大模型**：所有业务动作已完成，大模型不再返回 `tool_calls`，而是生成包含工单号、`400 元` 退差金额以及 `[SOP-01#P2]`、`[SOP-03#P2]` 角标的完整客服回复。
2. **流式切片推送与状态同步（`L439-L445`）**：
   - `L441-L443` 按每 16 个字符切片连续 `yield {"event": "token", ...}`（前端 `ReplyWithCitations` 组件将 `[SOP-01#P2]` 正则替换为蓝色可点击胶囊按钮，点击即可滚动高亮右侧原文）；
   - `L444` `yield {"event": "done", "data": {"model": ..., "state": list_all_state()}}` 同步全量最新工单状态并 `return` 结束连接。

---

## 四、内存中 `messages` 数组的 3 轮演变快照

```text
【初始化 (L432)】共 2 条：
  [0] system    | OPS_SYSTEM_PROMPT (含 15天/黑金30天价保铁律与角标规范)
  [1] user      | "我是王哲，订单 ORD-20261110 买了 22 天了...请帮我直接建工单！"

【Round 0 双工具并行取证后 (L447, L459, L465)】变为 5 条：
  [2] assistant | tool_calls=[{id:"c1", name:"search_sop_knowledge"}, {id:"c2", name:"get_order_detail"}]
  [3] tool(c1)  | "[SOP-01#P2] 《退换货与15天价保...》VIP黑金延长至30天...\n[SOP-03#P2] 黑金自动标为P0..."
  [4] tool(c2)  | "{\"found\": true, \"order\": {\"order_id\": \"ORD-20261110\", \"vip_tier\": \"VIP黑金会员\", \"days_since_order\": 22, ...}}"

【Round 1 落库建工单后 (L447, L476)】变为 7 条：
  [5] assistant | tool_calls=[{id:"c3", name:"create_support_ticket", arguments:"{\"priority\":\"P0\",\"refund_amount\":400...}"}]
  [6] tool(c3)  | "{\"ok\": true, \"ticket_id\": \"TK-1219-101\", \"priority\": \"P0\", \"refund_amount\": 400.0, ...}"

【Round 2 最终输出 (L439-L445)】：
  模型基于 [0]~[6] 直接产出含 [SOP-01#P2]、[SOP-03#P2] 与工单号 TK-1219-101 的客服回复 -> 切片推送 token -> done!
```
