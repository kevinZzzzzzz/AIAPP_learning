# 🔍 OpsMind (项目二 · Hybrid RAG 客服工作台) 后端 SSE 请求执行全链路与代码逐行走读

本文档以客服工作台（`:8882`）中最经典的**跨文档隐藏权益核验 + 自动建单**提问：
> **「我是王哲，订单 ORD-20261110 买了 22 天了，推理盒子现在降价了，我还能申请价保退差价吗？如果可以请帮我直接建工单！」**

为例，采用**全链路高清图集 + 逐行源码定位 + 真实数据包快照**的方式，完整拆解当浏览器向 `02_hybrid_rag_ops_desk/backend/app.py` 发出 `POST /api/chat_stream` 请求后，后端是如何完成 **BM25 + TF-IDF 向量 RRF 混合检索**、**双工具并行取证**、**跨文档发现黑金会员 30 天隐藏权益**、**核实 400 元实付差价** 并 **真实写入 SQLite 售后工单表** 的。

---

## 一、涉及的核心代码位置速查表

| 执行模块 | 源码文件与行号范围 | 核心函数 / 类 | 扮演角色 |
| :--- | :--- | :--- | :--- |
| **HTTP/SSE 底层网关** | `common/web_server.py` `L117-L140` | `MiniApp.handle_client` | 建立 `text/event-stream` 长连接，把业务层 `yield` 的字典实时拼成 `event: ...\ndata: ...\n\n` 刷给浏览器 |
| **路由挂载与热更新入口** | `02_hybrid_rag_ops_desk/backend/app.py` `L511-L538` | `build_web_app` / `add_doc` / `chat_stream` | 暴露 `/api/state`、`/api/add_doc`（在线热注入新制度）与 `/api/chat_stream` 流式对话入口 |
| **中英混合分词与检索引擎** | `02_hybrid_rag_ops_desk/backend/app.py` `L85-L205` | `tokenize_mixed` / `HybridRAGEngine` | 中英 Bi-gram 分词（`L85`）、BM25 稀疏打分（`L153`）、TF-IDF 余弦相似度（`L169`）与 RRF 倒数排名融合（`L186`） |
| **订单核验与工单持久化层** | `02_hybrid_rag_ops_desk/backend/app.py` `L210-L300` | `query_order_db` / `create_ticket_db` / `list_all_state` | 查询 `customer_orders` 核验客户等级与下单天数；向 `support_tickets` 插入 `P0/P1` 售后工单并提交事务 |
| **工具协议与防资损 SOP 铁律** | `02_hybrid_rag_ops_desk/backend/app.py` `L305-L375` | `OPS_TOOLS` / `OPS_SYSTEM_PROMPT` | 声明 3 个业务工具 JSON Schema，规定“先查制度 → 再核订单 → 符合条件才建单 + 强制标 `[SOP#]` 角标” |
| **客服 Agent 主循环引擎** | `02_hybrid_rag_ops_desk/backend/app.py` `L423-L485` | `OpsMindWorkspace.handle_chat_stream` | **核心大脑**：最多 5 轮 Tool Calling 循环，依次推送 `rag_hits` → `tool_call` → `ticket_created` → `token` → `done` |

---

## 二、全链路执行流程图（大字高清图文版）

### 1. 跨模块调用泳道时序图（从客户提问到 P0 工单落库）

![OpsMind POST+SSE 全链路大字版高清时序图](./assets/sse_full_sequence_diagram.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版时序图（已配置 22px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '22px', background: '#fff'}, 'sequence': {'actorFontSize': 22, 'messageFontSize': 21, 'noteFontSize': 20, 'width': 160, 'messageMargin': 46}}}%%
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

### 2. Hybrid RAG 双路融合检索算法与防资损工单决策树

![Hybrid RAG 算法与防资损工单决策图](./assets/control_and_state_flow.svg)

<details>
<summary>📌 点击展开 Mermaid 源码版控制流图（20px 大字号）</summary>

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '20px', background: '#fff'}}}%%
flowchart TD
    START(["进入 handle_chat_stream(user_message) · L431"])
    INIT["初始化 messages = [OPS_SYSTEM_PROMPT, user_message] · L432-L435"]
    LOOP{"for round_idx in range(5) · L437"}
    CHAT["client.chat(messages, tools=OPS_TOOLS, temp=0.1) · L438"]
    NO_TC{"resp.tool_calls 为空? · L439"}
    STREAM_OUT["每 16 字切片 yield token -> yield done(含 list_all_state) · L441-L445"]
    APPEND_ASST["messages.append(resp.to_assistant_message()) · L447"]
    FOR_TC{"遍历本轮所有 tc · L449"}

    T_RAG["search_sop_knowledge (L451)<br/>BM25 + TF-IDF 余弦 -> RRF 融合 Top-4<br/>yield event: rag_hits"]
    T_ORD["get_order_detail (L461)<br/>查 customer_orders 表核实等级与天数<br/>yield event: tool_call"]
    T_TKT["create_support_ticket (L467)<br/>INSERT support_tickets 真实落库<br/>yield event: ticket_created"]

    START --> INIT --> LOOP --> CHAT --> NO_TC
    NO_TC -->|"是 (已完成核验/建单)"| STREAM_OUT
    NO_TC -->|"否 (需调工具)"| APPEND_ASST --> FOR_TC
    FOR_TC -->|"查制度"| T_RAG --> LOOP
    FOR_TC -->|"查订单"| T_ORD --> LOOP
    FOR_TC -->|"建工单"| T_TKT --> LOOP
```

</details>

---

### 3. 数据查询与双通道拼接组装流水线图（怎么查、怎么拼数据？）

每次工具调用查出底层数据后，代码都会把数据**一分为二**进行拼接：**一路封装为结构化 JSON 通过 SSE 实时推给前端画界面**，**另一路序列化为文本/JSON 字符串拼回 `messages[]` 喂给下一轮大模型**：

![OpsMind 数据查询与双通道拼接流水线](./assets/data_pipeline_and_sse_assembly.svg)

---

## 三、分步逐行代码走读（针对王哲 `ORD-20261110` 提问）

### 第 1 步：服务启动预热阶段做了什么？（`backend/app.py` `L424-L429`）
在后端启动执行 `build_web_app()`（`L513`）实例化 `OpsMindWorkspace` 时，构造函数已经完成了两项内存与磁盘预热：
1. **初始化订单与工单库 `init_ops_db()`**（`L210-L251`）：
   在 `opsmind_desk.db` 中建好 `customer_orders` 和 `support_tickets` 两张表，并写入 4 条典型测试订单。其中王哲的记录为：
   - `order_id`: `"ORD-20261110"`，`customer_name`: `"王哲"`，`vip_tier`: **`"VIP黑金会员"`**
   - `paid_unit_price`: `4999.0`，`current_mall_price`: `4599.0`，`quantity`: `1`，`days_since_order`: **`22`**
2. **切分 SOP 文档并构建双索引 `self.rag.add_document(...)`**（`L427-L428` -> `L108-L144`）：
   - 按段落切分 4 篇制度文档，自动分配精确到段落的溯源编号（如 `SOP-01#P2`、`SOP-03#P2`）；
   - 调用 `tokenize_mixed()`（`L85-L95`）提取英文词元 + 中文单字 + 中文双字词（Bi-gram，如 `"价保"`、`"黑金"`、`"差价"`）；
   - 在 `_rebuild_index()`（`L120-L143`）中预计算好全局逆文档频率（BM25 `self.df`）以及每个切片的 L2 归一化 TF-IDF 向量（`self.tfidf_vecs`）。

---

### 第 2 步：进入 `handle_chat_stream` 第 1 轮循环（`round_idx = 0`）—— 双工具并行取证（`L431-L466`）
1. **建立 SSE 流通道**：前端 `POST /api/chat_stream` 命中 `chat_stream`（`L531-L536`），转交 `ws.handle_chat_stream(msg)`（`L431`），初始化 `[system, user]` 2 条消息。
2. **`L438` 第 1 次请求大模型**：
   ```python
   resp = await self.client.chat(messages=messages, tools=OPS_TOOLS, temperature=0.1)
   ```
   受 `OPS_SYSTEM_PROMPT`（`L369-L370`）铁律约束，大模型不会凭空猜测价保天数，而是在**同一次响应里直接返回 2 个并行的 `tool_calls`**：
   - `tc[0]`: `search_sop_knowledge(query="价保退差价规则 购买22天")`
   - `tc[1]`: `get_order_detail(order_id="ORD-20261110")`
3. **执行工具 1 —— Hybrid RAG 双路融合检索与拼接（`L451-L459` -> `L145-L205`）**：
   - **怎么查**：`self.rag.search(q, top_k=4)` 先在 `L153-L167` 跑 **BM25 稀疏打分**（锁死 `15天`、`30天`、`价保` 等精确制度词），再在 `L170-L184` 跑 **TF-IDF 稠密向量余弦相似度**，最后在 `L187-L196` 按 **RRF 倒数排名融合公式** 合并：
     ```python
     rrf_scores[cid] = 1.0 / (60 + rank_bm25[cid]) + 1.0 / (60 + rank_vec[cid])
     ```
     这一步成功把分散在两篇不同文档里的 **`SOP-01#P2`（常规 15 天价保与退差公式）** 和 **`SOP-03#P2`（VIP 黑金会员延长至 30 天 + P0 优先级）** 同时召回到 Top-4！
   - **怎么拼给前端（`L454`）**：`yield {"event": "rag_hits", "data": {"query": q, "hits": hits}}`，前端右侧知识面板立即渲染出带 RRF 分数的 4 张制度原文卡片。
   - **怎么拼给大模型（`L455-L459`）**：用 `"\n\n".join([f"[{h['chunk_id']}] 《{h['doc_title']}》: {h['text']}" for h in hits])` 拼成带标准角标前缀的纯文本，作为第 1 条 `role="tool"` 消息塞入 `messages`。
4. **执行工具 2 —— SQLite 订单查询与拼接（`L461-L465` -> `L254-L261`）**：
   - **怎么查**：`query_order_db("ORD-20261110")` 用 `sqlite3.Row` 查出订单行并通过 `dict(row)` 转成字典。
   - **怎么拼**：先在 `L464` `yield {"event": "tool_call", ...}` 让前端展示订单核验胶囊；再在 `L465` 用 `json.dumps(res, ensure_ascii=False)` 转成 JSON 字符串，作为第 2 条 `role="tool"` 消息塞入 `messages`（**此时 `messages` 增长到 5 条**）。

---

### 第 3 步：第 2 轮循环（`round_idx = 1`）—— 交叉核验隐藏权益并写库建 P0 工单（`L437-L477`）
1. **`L438` 第 2 次请求大模型**：此时大模型同时看到了 `messages[3]`（两篇 SOP 条款）和 `messages[4]`（王哲订单实况），完成跨文档逻辑闭环：
   - 普通客户 15 天超期，但王哲 `vip_tier == "VIP黑金会员"`，适用 `[SOP-03#P2]` 的 **30 天延长价保期**（`22 <= 30`，**完全合规！**）；
   - 应退差价 = `(4999.0 - 4599.0) × 1 = 400.0` 元；
   - 黑金客户工单优先级必须设为 **`"P0"`**。
   大模型随即返回工具调用：`create_support_ticket(order_id="ORD-20261110", ticket_type="price_protect", priority="P0", refund_amount=400, reason="...")`。
2. **真实写入 SQLite 工单表并双路同步（`L467-L476` -> `L264-L291`）**：
   ```python
   cur.execute(
       "INSERT INTO support_tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
       (ticket_id, order_id, cust_name, ticket_type, priority, round(refund_amount, 2), reason, "待财务/仓配执行", created_at),
   )
   conn.commit()
   ```
   - `L475` 立即推送 `yield {"event": "ticket_created", "data": res}` —— 前端右侧「实时售后工单库」无需刷新页面，当场插入一条红色高亮的 `P0` 工单（退差 `¥400.00`）！
   - `L476` 将建单回执 JSON（含新生成的 `ticket_id`）追加进 `messages`（**此时 `messages` 增长到 7 条**）。

---

### 第 4 步：第 3 轮循环（`round_idx = 2`）—— 流式推送带 `[SOP#]` 可点击角标的回复（`L438-L445`）
1. **`L438` 第 3 次请求大模型**：检索、核单、建单三步全部齐备，大模型不再返回 `tool_calls`，直接生成包含工单号、`400 元` 退差明细以及 `[SOP-01#P2]`、`[SOP-03#P2]` 引用角标的客服答复。
2. **切片流式打字机输出与终态同步（`L439-L445`）**：
   ```python
   text = resp.content or "已完成处理。"
   for i in range(0, len(text), 16):
       await asyncio.sleep(0.012)
       yield {"event": "token", "data": {"text": text[i : i + 16]}}
   yield {"event": "done", "data": {"model": resp.model_used, "state": list_all_state()}}
   return
   ```
   - 前端每收到一帧 `token` 就累加渲染文本，并用正则把 `[SOP-01#P2]` 渲染成可点击的蓝色溯源胶囊——点击胶囊即可自动滚动并闪烁高亮右侧对应的 SOP 原文卡片！

---

## 四、内存中 `messages` 数组的 3 轮演变图解

![OpsMind 内存中 messages 数组在 3 轮循环中的增长快照](./assets/memory_context_evolution.svg)

```text
【刚进入 handle_chat_stream 时 (L432)】共 2 条：
  [0] role="system"    | OPS_SYSTEM_PROMPT（含先查制度、再核订单、黑金30天、强制标 [SOP#] 角标等铁律）
  [1] role="user"      | "我是王哲，订单 ORD-20261110 买了 22 天了...请帮我直接建工单！"

【Round 0 双工具并行取证后 (L447, L459, L465)】变为 5 条：
  [2] role="assistant" | content="", tool_calls=[{id:"c1", name:"search_sop_knowledge"}, {id:"c2", name:"get_order_detail"}]
  [3] role="tool"(c1)  | "[SOP-01#P2] 《退换货与15天价保管理办法》...VIP黑金会员可延长至30天...\n\n[SOP-03#P2] 黑金工单自动标为 P0..."
  [4] role="tool"(c2)  | "{\"found\": true, \"order\": {\"order_id\": \"ORD-20261110\", \"vip_tier\": \"VIP黑金会员\", \"days_since_order\": 22, \"paid_unit_price\": 4999.0, \"current_mall_price\": 4599.0}}"

【Round 1 写入 SQLite 工单表后 (L447, L476)】变为 7 条：
  [5] role="assistant" | content="", tool_calls=[{id:"c3", name:"create_support_ticket", arguments:"{\"order_id\":\"ORD-20261110\",\"priority\":\"P0\",\"refund_amount\":400...}"}]
  [6] role="tool"(c3)  | "{\"ok\": true, \"ticket_id\": \"TK-1220-101\", \"priority\": \"P0\", \"refund_amount\": 400.0, \"status\": \"待财务/仓配执行\"}"

【Round 2 最终输出 (L439-L445)】：
  模型基于 [0]~[6] 不再发 tool_calls，直接产出带 [SOP-01#P2]、[SOP-03#P2] 角标与工单号 TK-1220-101 的客服回复 -> 切片推 token -> done!
```

---

## 五、补充：另外两条高频业务分支是怎么走代码的？

1. **防资损拒单分支（例如提问：「李娜订单 `ORD-20261005` 买了 58 天要求退差价」· `L372` & `L439`）**
   - **代码走向**：Round 0 同样并行执行 `search_sop_knowledge` 和 `get_order_detail("ORD-20261005")`，查出李娜是 `普通企业会员` 且 `days_since_order = 58`（远超普通会员 15 天上限）。
   - **防资损效果**：Round 1 大模型判定 `58 > 15` 不符合价保条件，**绝不调用 `create_support_ticket`**（`support_tickets` 表零写入），直接进入 `if not resp.tool_calls:`（`L439`）礼貌拒绝并附上 `[SOP-01#P2]` 原文依据。
2. **在线热注入新规分支（前端点击「注入新 SOP 文档」`POST /api/add_doc` · `L522-L529` -> `L108-L143`）**
   - **代码走向**：调用 `ws.rag.add_document(doc_id, title, content)`，新文档当场按双换行切块追加进 `self.chunks`，并立即执行 `self._rebuild_index()` 在毫秒级重算全局 BM25 `df` 与 TF-IDF 向量矩阵。**无需重启 Python 服务**，下一秒提问新规内容就能立刻被 RRF 检索命中并标出 `[SOP-05#P1]` 角标！


---

## 六、核心算法专项深挖：`HybridRAGEngine.search` 混合检索逐行拆解（`backend/app.py` `L145-L205`）

当第 1 轮循环在 `L453` 调用 `self.rag.search(q, top_k=4)` 时，`HybridRAGEngine.search`（`L145-L205`）在纯 Python 内存中执行了完整的 **“双路召回（BM25 + TF-IDF 余弦）+ RRF 倒数排名融合重排”** 四步流水线：

```mermaid
%%{init: {'theme': 'default', 'themeVariables': {'fontSize': '18px'}}}%%
flowchart LR
    Q["0. 前置校验与分词 (L146-L152)"] --> B["1. BM25 稀疏词项打分 (L153-L168)"]
    Q --> V["2. L2 归一化 TF-IDF 余弦点积 (L169-L185)"]
    B --> R["3. RRF 倒数排名融合与平局破除 (L186-L196)"]
    V --> R
    R --> O["4. 浅拷贝封装 Top-K 结果输出 (L198-L205)"]
```

### 1. 前置空值守卫与混合分词（`L146-L152`）
```python
if not self.chunks:
    return []
q_tokens = tokenize_mixed(query)
if not q_tokens:
    return []
n_docs = len(self.chunks)
```
* **边界防御**：若知识库为空，或用户输入仅包含标点符号导致分词结果 `q_tokens` 为空，立即返回 `[]`，避免后续除零或无效遍历。
* **多粒度词元提取**：`tokenize_mixed(query)`（`L85-L95`）同时提取 **英文/数字词元 + 中文单字 + 中文双字词（Bi-gram）**，既能锁住 `15`、`30`、`P0` 等精确制度阈值，又能捕捉 `"价保"`、`"黑金"`、`"差价"` 等双字语义组合。

### 2. 第一路召回：BM25 稀疏关键词相关性打分（`L153-L168`）
遍历每个知识切片词元列表 `self.doc_tokens`，按经典 Okapi BM25 公式累加命中词得分：

$$\text{Score}_{\text{BM25}} = \sum_{qt \in q\_tokens} \ln\left(1 + \frac{N - df(qt) + 0.5}{df(qt) + 0.5}\right) \cdot \frac{f \cdot (k_1 + 1)}{f + k_1 \cdot \left(1 - b + b \cdot \frac{dl}{\text{avg\_dl}}\right)}$$

* **`idf` 逆文档频率（`L164`）**：越稀有的业务专有名词（如 `"黑金"`、`"价保"`），出现过的切片数 `df_t` 越小，`idf` 权重越高；而 `"的"`、`"可"` 等高频虚词权重趋近于低值。
* **`k1 = 1.5` 词频饱和度（`L154, L166`）**：抑制同一关键词在单段重复出现带来的线性刷分——出现 10 次并不会比出现 2 次高 5 倍。
* **`b = 0.75` 文档长度归一化（`L154, L166`）**：通过 `dl / self.avg_dl` 对超长段落施加惩罚，防止长段落仅因字数多、碰巧撞上零散词就压过短小精悍的核心条款。

### 3. 第二路召回：L2 归一化 TF-IDF 向量余弦相似度（`L169-L185`）
1. **构造单位长度查询向量 `q_vec`（`L170-L179`）**：
   采用与索引构建 `_rebuild_index`（`L138-L143`）严格一致的对数词频加权 `(1 + math.log(cnt)) * idf`，最后除以模长 `q_norm = math.sqrt(q_norm_sq) or 1.0`，将 `q_vec` 归一化为模长等于 `1` 的单位向量。
2. **稀疏字典点积加速（`L181-L185`）**：
   ```python
   for i, d_vec in enumerate(self.tfidf_vecs):
       cos = sum(w * d_vec.get(term, 0.0) for term, w in q_vec.items())
       vec_scores.append((i, cos))
   ```
   由于文档向量 `d_vec` 与查询向量 `q_vec` 的模长均已归一化为 `1`，余弦公式 $\frac{A \cdot B}{\|A\|\|B\|}$ 分母恒为 `1`，直接退化为**仅遍历 `q_vec` 中十几个非零查询词的稀疏点积**，无需遍历全库词表，达到微秒级计算速度。

### 4. RRF（Reciprocal Rank Fusion）倒数排名融合与输出封装（`L186-L205`）
1. **为什么用 RRF 而不是直接把两路分数相加？（`L187-L195`）**
   * BM25 分数无固定上限（通常 `0 ~ 20+`），而余弦相似度严格落在 `[0, 1]`，直接相加会导致余弦信号被 BM25 彻底淹没。
   * 代码先将两路各自降序排列映射为名次字典 `bm25_rank[idx]` 与 `vec_rank[idx]`（从 `0` 开始计名次），再按平滑常数 `60` 计算倒数排名和：
     ```python
     rrf = 1.0 / (60 + bm25_rank[idx]) + 1.0 / (60 + vec_rank[idx])
     ```
     免去分数量纲归一化烦恼，优先把**“两路排名都靠前”的双路共识切片**（如 `SOP-01#P2` 与 `SOP-03#P2`）推向榜首。
2. **平局破除（Tie-breaking）二次排序技巧（`L196`）**：
   ```python
   fused.sort(key=lambda x: (x[1], x[2] + x[3]), reverse=True)
   ```
   当两个切片的 RRF 分数并列相同时（例如切片 A 排名为 `(0, 2)`，切片 B 排名为 `(2, 0)`，两者 `rrf` 分值完全相等），自动启用元组第二关键字 `x[2] + x[3]`（即 `bm25_score + cosine_score` 原始得分之和）决出先后，保证排序结果稳定且确定。
3. **浅拷贝防索引污染（`L198-L205`）**：
   截取 `fused[:top_k]` 后，使用 `item = dict(self.chunks[idx])` 创建新字典副本再挂载 `rrf_score`、`bm25_score`、`cosine_score`，避免原地修改 `self.chunks` 污染内存常驻索引。

### 5. 代码走读延伸细节（面试加分视角）
* **查询词重复权重（`L160`）**：`for qt in q_tokens:` 未做 `set(q_tokens)` 去重，若客户提问中多次重复强调某一核心诉求词，其 BM25 权重会按出现次数自然放大。
* **零命中噪音过滤演进**：当前 `L193` 会对全量 `n_docs` 计算名次，若输入一段与售后完全无关的闲聊（两路得分均为 `0`），仍会按默认名次返回前 `top_k` 条（分数显示为 `0.0`）；在更高阶生产实现（见 `enterprise-ai-project/backend/app/services/rag_service.py` `L141`）中，增加 `if bm25_map[idx] + vec_map[idx] <= 0: continue` 即可彻底截断零信号切片。
