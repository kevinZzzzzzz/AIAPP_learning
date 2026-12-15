# 🎯 AI 应用开发工程师面试深度追问与标准答案手册（基于 `enterprise_ai_demos` 全栈实战库）

> **适用岗位**：AI 应用开发工程师 /大模型 Agent 研发工程师 / AI 全栈工程师 / LLMOps 平台工程师  
> **覆盖项目矩阵**：
> - `01_nl2sql_bi_copilot`（DataPulse：Text-to-SQL 只读沙箱 + 错误自愈 + 天气多工具联动 + Generative UI 图表）
> - `02_hybrid_rag_ops_desk`（OpsMind：BM25 + Bi-gram 向量 RRF 混合检索 + 可点击溯源 + 核单算差价写库闭环）
> - `03_multi_agent_pr_guardian`（CodeHelm：`asyncio.gather` 双专家并发会诊 + 隔离沙箱真跑 `unittest` 多轮对抗自愈）
> - `04_mcp_multi_agent_nexus`（NexusFlow：装饰器零 `if/elif` 工具注册表 + `inproc/stdio` 双传输层 MCP 总线 + 热插拔 + HITL 人工审批）
> - `enterprise-ai-project`（生产级底座：FastAPI + 本地 MySQL 9 表读写分离 + Redis 限流与滑动窗口 + RBAC/ACL 权限隔离 + 真实 TTFT 采集与黄金评测集）

---

## 💡 开篇：1 分钟项目亮剑话术（面试自我介绍 / 项目总述模板）

> **面试官：“请挑一个你最有代表性的 AI 应用项目介绍一下。”**

**高分回答话术（演进式叙事）：**
“我构建了一套从**单点领域智能体**演进到**企业级多智能体 + MCP 生产底座**的全栈 AI 应用工程（前后端分离，React 18 + TS + Fetch 流式前端，FastAPI + MySQL + Redis 异步后端）：
1. **在数据与知识获取层**，我落地了 **Text-to-SQL**（词法白名单 + MySQL `READ ONLY` 只读事务物理隔离 + 报错自愈 + Generative UI 动态图表）和 **Hybrid RAG**（父子层级切片 + 检索前部门 ACL 标量过滤 + BM25 与向量 RRF 倒数排名融合 + 前端角标精确溯源）。
2. **在多智能体与工具治理层**，为了解决单一 Agent 挂载几十个工具导致 Token 暴涨和选错工具的问题，我引入了 **Supervisor 动态 JSON 路由 + 3 个最小权限专职 Agent（数据、合规、履约）并发编排**；底层基于 **MCP（Model Context Protocol）** 实现了装饰器注册表（彻底消灭 `if/elif` 分支），同时打通了进程内高速调用与**独立子进程 `stdio` JSON-RPC 2.0 通信**，支持前端在线热插拔。
3. **在生产安全与 LLMOps 闭环层**，高危写操作（如跨仓库存调拨、大额赔付）全部收口到 **Human-in-the-Loop（HITL）人工审批 + RBAC 鉴权 + MySQL 原子事务**；同时接入了 Prompt 越狱护栏、Redis 限流与滑动窗口记忆、真实上游 `stream=True` 首字延迟（TTFT）监控、用户点踩 BadCase 回流池与 6 项黄金基准回归评测集。”

---

## 模块一：Text-to-SQL、安全沙箱与 Generative UI 深度追问（项目 01 & 生产版）

### Q1：让大模型直接写 SQL 查业务库非常危险，而且容易“瞎编列名或漏掉退款订单”，你在工程上是怎么同时保证**绝对安全**和**高准确率**的？

**【考察意图】** 考察候选人是否真正做过生产级 Text-to-SQL，知不知道“不能只靠 Prompt 叮嘱大模型别删表”。

**【标准答案】**
我在项目里从**纵深安全防线（3 层）**和**准确率工程（4 招）**两个维度做了刚性约束：

1. **三层安全纵深防线（杜绝删库、注入与隐私越界）**：
   - **第一层：词法与语句结构拦截（`validate_readonly_sql` / `validate_readonly_mysql`）**：剥离末尾分号后，一旦中间仍含 `;` 立即拒绝（防多语句拼接注入）；强制首词只能是 `SELECT` 或 `WITH`；正则封杀 `DROP / DELETE / UPDATE / INSERT / PRAGMA / ATTACH / SLEEP / OUTFILE` 等高危词。
   - **第二层：系统隐私表黑/白名单隔离（`FORBIDDEN_SYSTEM_TABLES`）**：在 `enterprise-ai-project` 的 `guardrails.py` 中，即使攻击者构造合法的 `SELECT * FROM ai_chat_messages` 或 `mysql.user` 企图偷看他人聊天记录或审批表，也会被表级护栏直接拦截，限定只能访问 `biz_regional_orders` 与 `biz_warehouse_inventory`。
   - **第三层：数据库内核级物理只读隔离（兜底铁闸）**：绝不把读写连接池给 AI 用。SQLite 侧通过 URI `sqlite3.connect("file:...?mode=ro", uri=True)` 从操作系统文件句柄级禁写；MySQL 侧独立开辟只读连接池 `ro_engine`，每次查询强制执行 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY`，并在 `finally` 中 `rollback()`，即便词法正则被绕过，数据库内核也会直接拒绝任何写操作。

2. **四项准确率提升手段（消除字段与口径幻觉）**：
   - **DDL + `LIMIT 2` 真实数据采样（`get_schema_summary` / `inspect_business_tables_ddl`）**：光给 `CREATE TABLE` 模型不知道 `city` 存的是 `'上海'` 还是 `'Shanghai'`，不知道 `status` 是 `'completed'` 还是 `1`。附带 2 行真实样本后，条件值匹配准确率大幅提升，且仅消耗极少 Token。
   - **Schema 降维设计**：在 `orders` 表适度冗余 `order_month (YYYY-MM)` 字段，避免模型在不同数据库方言下写错 `strftime` 或 `DATE_FORMAT`。
   - **业务口径显式注入**：在工具描述和 `SYSTEM_PROMPT` 双重声明“统计营收/GMV 默认加 `WHERE status = 'completed'` 排除退款单”、“金额统一 `ROUND(..., 2)`”。
   - **结果集双层限流防爆上下文**：数据库层 `fetchmany(50)` 供前端渲染表格与导出 CSV；喂回大模型做归因总结时再截断为 `rows[:30]`，既够看清分布，又防止几千行明细撑爆 Context Window。

---

### Q2：详细讲讲你的 SQL Self-Correction（错误自愈）机制是怎么闭环的？这里面有什么容易踩的坑？

**【考察意图】** 考察 ReAct / Function Calling 状态机细节掌控力，以及异常边界意识。

**【标准答案】**
1. **自愈闭环链路**：
   - 当模型调用 `execute_bi_sql` 生成了错误列名（例如把 `total_amount` 写成 `amount`）或方言不支持的函数时，`execute_readonly_query` 的 `try...except` 会捕获数据库 `OperationalError`，不让进程崩溃，而是返回结构化结果 `{"ok": False, "sql": safe_sql, "error": str(exc)}`。
   - Agent 主循环看到 `ok == False`，一方面向前端 `yield {"event": "sql_error", ...}` 亮起自愈告警卡片让用户感知透明过程；另一方面把 `"SQL 执行失败: <具体报错>。请检查表名/列名并修正 SQL 重试。"` 作为一条 `role: "tool"`（绑定对应的 `tool_call_id`）追加进 `messages`，进入下一轮循环。
   - 下一轮模型同时看到之前的表结构 DDL 和精确报错位置，通常 1 次重试就能改对。
2. **三个必须处理的工程坑**：
   - **坑 1：死循环烧钱风险**：有些复杂问题模型可能对着同一个报错反复生成一样的错误 SQL，所以外层绝不能写 `while True`，我设置了 `for step_idx in range(6)` 最大步数熔断，耗尽仍未成功则补发 `done` 兜底收尾。
   - **坑 2：协议配对错误（400 Bad Request）**：每次处理 `resp.tool_calls` 前，**必须先执行 `messages.append(resp.to_assistant_message())`**，再追加每一条携带 `tool_call_id` 的 `role: "tool"` 消息；漏掉助手调用记录或某个并行 `tool_call_id` 没回填结果，下一轮调 DeepSeek/OpenAI 接口会直接报 400。
   - **坑 3：词法护栏异常位置差异**：如果 `validate_readonly_sql` 放在 `try` 块**外部**（如 `01` 项目的设计），遇到 `DROP TABLE` 会直接抛异常由网关转为 `event: error` 硬阻断红队攻击（不给恶意注入重试机会）；而如果在 `04` 项目的 `query_erp_sql` 中放进 `try` 块内部，则连语法不规范也能转成 `ok: False` 让模型重写，可根据安全策略灵活取舍。

---

### Q3：你的 Generative UI（后端 AI 决定图表形态，前端自动画图）是怎么设计的？如果用户刷新页面或点开历史会话，图表怎么还原？

**【考察意图】** 考察 AI 原生 UI 契约设计与持久化状态设计。

**【标准答案】**
1. **工具契约驱动 UI（Tool-Driven Generative UI）**：
   - 我们没有让大模型在自然语言里写一段容易解析失败的 Markdown 图表配置，而是直接把 UI 规格嵌进 `execute_bi_sql` 的 Function Calling 必填 JSON Schema：`chart_type`（枚举 `bar | line | donut | table`）、`chart_title`、`x_key`、`y_key`。
   - **后端缺省列兜底**：防止模型偶发漏填坐标轴别名或填错，后端在拿到查询列 `cols` 后执行 `x_key = args.get("x_key") or cols[0]`、`y_key = args.get("y_key") or cols[1]`，随 `event: sql_result` 下发。
   - **图表先行、文案后至**：`sql_result` 一发出，前端 Canvas 画布（`ChartCanvas.tsx`）和明细表立刻渲染出来，同时前端提供 `overrideChartType` 本地状态，用户切柱状图/折线图/表格无需再次消耗大模型 Token；与此同时后端无缝切入 `stream_text(temperature=0.3)` 逐字流式输出归因报告，体感延迟极低。
2. **历史会话无损回显（`ui_payload` 快照设计）**：
   - 在生产版 `enterprise-ai-project` 的 MySQL `ai_chat_messages` 表中，除了存 `content` 文本，专门设计了 JSON 列 `tool_calls`、`citations` 和 `ui_payload`（存入当轮的 `sql_result` 与 `hitl_proposal`）。
   - 用户点击左侧历史会话调用 `GET /api/v1/chat/sessions/{uid}/messages` 时，前端直接从 `lastAsst.ui_payload.sql_result` 无损恢复当时的图表、数据表、引用卡片以及 `TTFT` 耗时指标。

---

### Q4：在 `01` 项目中，当用户问“结合上海今天的天气分析上海成交额”这种跨工具问题时，你是怎么防止模型查完 SQL 就提前结束的？这种写法有什么局限，后来又是怎么演进的？

**【考察意图】** 考察候选人对自己代码中“权宜之计 vs 架构演进”的反思能力。

**【标准答案】**
- **单 Agent 阶段的门控解法**：在 `01` 项目里，为了减少一轮非流式 `chat()` 的等待，SQL 查询成功后设计了“直通 `stream_text` 总结并 `return`”的捷径。但这带来一个副作用：如果用户同时问了天气和销售，而模型第 2 轮先调了 `execute_bi_sql` 还没调 `get_weather`，捷径就会直接 `return` 把天气漏掉。因此我在 `run_stream` 入口加了 `weather_requested` 关键词检测和 `weather_called` 状态位，只有满足 `tc == resp.tool_calls[-1] and (not weather_requested or weather_called)` 时才放行进总结。
- **局限性与架构演进**：这种布尔标记如果扩展到 10 种业务工具（库存、工单、物流、审批），状态组合会指数级爆炸，完全不可维护。所以在项目 `04` 和 `enterprise-ai-project` 中，我把它彻底重构为 **Supervisor + 多专职 Agent 并发编排 + Chief Synthesizer 统一收口**：所有专职子 Agent 在 `asyncio.gather` 中各自独立跑完工具循环，全部结束后统一交由 Synthesizer 流式合成，既消除了硬编码布尔门控，又把串行查工具变成了并行查工具！

---

## 模块二：Hybrid RAG 混合检索、父子切片、权限隔离与业务闭环（项目 02 & 生产版）

### Q5：为什么你们不直接调一个 Embedding 向量检索，而要自己做 BM25 + Bi-gram 向量 + RRF（倒数排名融合）？RRF 相比直接把两个分数加权相加好在哪？

**【考察意图】** RAG 核心高频必考题！考察稀疏检索与稠密检索互补原理及 RRF 数学直觉。

**【标准答案】**
1. **为什么必须做混合检索（Hybrid Search）**：
   - **纯稠密向量检索的短板**：对企业制度里的**精确专有名词、型号编码、阈值数字、错误码**（如 `ORD-20261110`、`15天` vs `30天`、`120 RPM`、`P0`、`DOC-03`）非常不敏感，容易把语义相近但型号/数字不同的段落排到前面；且在离线或部分只提供 Chat 接口（如纯 DeepSeek API 无 `/embeddings`）的环境下无法独立工作。
   - **BM25 + 中英 Bi-gram 向量的互补**：`tokenize_mixed` 同时提取英文数字词元、中文单字与中文双字（Bi-gram）。BM25 利用精确词频饱和度（`k1=1.5`）和文档长度归一化（`b=0.75`）死死锁住专有名词与数字红线；L2 归一化的 TF-IDF / 向量余弦相似度则捕捉词汇局部搭配与表述变形。
2. **为什么用 RRF（Reciprocal Rank Fusion）而不是 `0.5 * BM25 + 0.5 * Cosine` 线性加权**：
   - **量纲与分布完全不同**：BM25 分数无上限（可能是 `0 ~ 18.5`，随查询词多少剧烈波动），而余弦相似度严格在 `[0, 1]` 之间。直接加权会被 BM25 彻底主导；如果做 Min-Max 归一化，当某次查询只有 1 条弱相关和几条完全无关结果时，弱相关那条也会被强行拉到 `1.0` 造成失真。
   - **RRF 公式优势**：
     $$\text{RRF}(d) = \frac{1}{k + \text{rank}_{\text{BM25}}(d)} + \frac{1}{k + \text{rank}_{\text{Vec}}(d)}$$
     它只看**排名名次**不看绝对分值，天然免归一化、不受极端离群高分干扰；常数 $k$（项目中取 `20` 或 `60`）起**平滑阻尼作用**，防止某一路偶然排第 1（$1/1=1.0$）压倒另一路排第 2、第 3 的双路共识文档，优先把“两路都排在前列”的高置信切片顶上 Top-1。
   - **零信号截断防幻觉**：在生产版 `rag_service.py` 中，我还加了 `if raw_signal <= 0.0: continue` 过滤——如果某切片两路原始得分都为 0，即使库里文档很少也绝不靠 RRF 默认名次强行召回，避免无关上下文诱导大模型胡说。

---

### Q6：企业知识库最头疼的两个问题——“切片太碎导致丢上下文”和“不同部门员工搜出机密文档（如财务薪酬）”，你在 `enterprise-ai-project` 里是怎么解决的？

**【考察意图】** 考察生产级高级 RAG（Parent-Child Chunking & Pre-filtering ACL）。

**【标准答案】**
1. **父子层级切片回表（Parent-Child Chunking）解决“检索精度 vs 上下文完整度”矛盾**：
   - 如果切片切得很大（如 1500 字），向量语义会被稀释，检索不准；如果切得很小（如 150 字），命中了“单次调拨补足至 1.5 倍”，却丢了前一段“什么条件下才允许触发调拨”的前提，大模型就会断章取义。
   - 在 `KBDocumentChunk` 表中，我同时存储小粒度子块 `content` 与其所属完整章节 `parent_content`（及 `parent_chunk_uid`、`section_path`）。**检索打分时用小粒度子块做高精度匹配，命中回传给 Agent 时随路带回 `parent_excerpt / parent_content`**，兼得高召回精度与完整语义逻辑。同时入库校验 `file_sha256` 防止同一篇制度重复入库。
2. **标量前置过滤（Pre-filtering）而非后置过滤（Post-filtering）解决跨部门机密隔离**：
   - **为什么绝不能用 Post-filtering（先取 Top-3 再踢掉无权限文档）**：假设全库跟“年度毛利与奖金”最相关的前 3 个切片全都属于 `FINANCE` 机密文档 `[DOC-03]`，如果先检索 Top-3 再按 `OPS` 角色过滤，过滤完结果就变成了**空集 `[]`**，把原本 `ALL` 公开制度里也提到的相关合规条款挤没了！
   - 在 `rag_service.py` 的 `search()` 第一步，我们先执行 **Pre-filtering**：
     `allowed_indices = [idx for idx, ch in enumerate(self.chunks) if user.role == "admin" or ch["dept_id"] in ("ALL", user.dept_id)]`
     只允许当前角色有权访问的切片进入打分池。我在 `eval_service.py`（`EVAL-05`）中专门写了自动化断言：同一句查询高管薪酬毛利的问句，`analyst(OPS)` 召回集绝不包含 `DOC-03`，而 `admin` 精准召回 `DOC-03`。

---

### Q7：在项目 `02`（OpsMind）中，AI 不仅回答制度，还会自动核算退差价并往数据库写售后工单。怎么防止客户“话术诱导薅羊毛”（比如买了 58 天硬让 AI 建退差价工单）？

**【考察意图】** 考察 Agentic Workflow 中“大模型柔性推理”与“业务刚性规则”的边界把控。

**【标准答案】**
1. **多源事实交叉核验（拒绝单凭用户嘴说）**：
   - 用户在对话里说“我昨天刚买的降价了快给我退 1000 块”，Agent 绝不能轻信。`OPS_SYSTEM_PROMPT` 强制要求首轮通过 **Parallel Tool Calling** 同时调用 `search_sop_knowledge`（查官方价保公式与天数红线）和 `get_order_detail`（从 `customer_orders` 查真实的 `paid_unit_price`、`current_mall_price`、`quantity`、`days_since_order` 和 `vip_tier`）。
   - 这样既能识别出“王哲买了 22 天虽然超过常规 15 天，但他是 **VIP黑金会员享有 30 天隐藏延保且应建 P0 工单**”，也能识别出“李娜普通会员已买 58 天不符合价保，礼貌拒单并引导 365 天硬件只换不修”。
2. **生产级兜底原则：涉及资金/写库必须在工具函数内或 HITL 层做确定性代码校验**：
   - 面试时一定要强调：**Prompt 约束只能防 95% 的误判，不能作为资金安全的唯一防线**。在生产环境中，一方面要在 `create_support_ticket` 代码内部复核 `order_id` 真实价保周期与金额上限；另一方面，对于大额赔付或改库存（如项目 `04` 与 `enterprise-ai-project`），直接剥夺 Agent 直接执行权，改为调用 `propose_hitl_action` 生成 `PENDING` 审批单，由人类管理员审批后原子执行。

---

## 模块三：Multi-Agent 协同编排、并发通信与沙箱验证（项目 03 & 04）

### Q8：你在项目 `03`（CodeHelm）和项目 `04`（NexusFlow）里都用了 Multi-Agent，这两种多智能体架构有什么本质区别？分别适合什么业务场景？

**【考察意图】** 考察对主流 Multi-Agent 设计模式（Workflow DAG vs Dynamic Supervisor）的选型判断力。

**【标准答案】**
这两个项目恰好代表了工业界最主流的**两种互补编排范式**：

| 对比维度 | 项目 `03` CodeHelm：**确定性流水线 + Fan-out/Fan-in + 对抗自愈** | 项目 `04` NexusFlow：**Supervisor 动态路由 + 最小权限专家池** |
| --- | --- | --- |
| **控制流谁决定** | **代码状态机决定**（固定 Stage 1 红队单测 → Stage 2 双专家并发 → Stage 3 Fixer 最多 3 轮回归） | **Supervisor 大模型（JSON Mode）动态决定**（可只唤醒 1 个专家，也可同时唤醒 3 个） |
| **解决的核心痛点** | 消除单角色盲区（安全视角 vs 性能/边界视角分离），并用**真实单测执行**替代不靠谱的大模型“自我反思” | 解决开放式对话意图多变、单 Agent 挂载工具过多导致选错工具与越权的问题 |
| **典型适用场景** | CI/CD 代码审查、自动化 Bug 修复、合同多维度合规批注等**SOP 阶段极其固定**的批处理/流水线任务 | 企业统一门户助手、运营指挥台等**用户提问跨度极大**（有时只问一句趋势，有时要跨查数+查制度+提审批）的交互式场景 |

---

### Q9：在项目 `03` 里，你是怎么安全执行大模型生成的代码做验证的？在项目 `04` 里，3 个子 Agent 用 `asyncio.gather` 并发跑时，又是怎么实时把各自的工具进度推给前端 SSE 的？

**【考察意图】** 考察 Python 异步并发编程（`asyncio.Queue` 扇入流式汇聚）与代码沙箱工程细节。

**【标准答案】**
1. **隔离沙箱执行（Execution-Grounded Verification）**：
   - 使用 `with tempfile.TemporaryDirectory(prefix="codehelm_sbx_") as tmpdir:` 每次创建独立临时目录写入 `target_module.py` 与 `test_suite.py`，跑完自动清理，防跨请求状态污染；
   - 使用 `subprocess.run([sys.executable, "-m", "unittest", "test_suite.py", "-v"], cwd=tmpdir, capture_output=True, timeout=8.0)` 独立子进程执行，**8 秒硬超时**防止模型写出 `while True` 死循环拖死服务器；并用 `await asyncio.to_thread(...)` 把同步子进程丢进线程池，不阻塞异步主循环；
   - 若单测未全绿，把上一轮修复出的 `candidate_code`（而非永远拿最初的原始代码）和最新失败 Traceback 一起喂给下一轮 `Lead Fixer`，最后用标准库 `difflib.unified_diff` 生成标准补丁供前端 `DiffViewer` 高亮渲染与一键采纳。
2. **多并发 Agent 的实时流式遥测汇聚（`asyncio.Queue` 扇入模式）**：
   - **痛点**：Python 的异步生成器（`async def` + `yield`）不能在 `asyncio.gather(task1, task2, task3)` 的子任务内部直接向外部 HTTP 响应流 `yield`；如果等 `await asyncio.gather(...)` 返回后再推事件，前端就会黑屏卡顿十几秒才一次性蹦出所有步骤。
   - **解法**：在主协程创建一个共享 `queue = asyncio.Queue()` 传给所有并发启动的 `_run_specialist` 任务。每个子 Agent 在跑的过程中随时 `await queue.put(evt)`（推送 `agent_start`、`tool_call`、`sql_result`、`rag_citations`、`hitl_proposal`）；同时单独起一个守护协程 `_gather_done` 等待所有子任务完成后向队列塞入一个哨兵事件 `{"event": "_done_all", "results": ...}`。主协程只需 `while True: evt = await queue.get()` 就能毫秒级把 3 个并发专家的穿插进展实时 `yield` 给前端拓扑图！

---

## 模块四：MCP（Model Context Protocol）总线、工具治理与 HITL 审批（项目 04 & 生产版）

### Q10：真实开发里如果有几十上百个业务工具，会遇到什么问题？你是怎么用注册表和 MCP 解决的？

**【考察意图】** 考察工具扩展性架构设计、Token 成本意识与 MCP 协议理解。

**【标准答案】**
1. **上百个工具直接塞给单 Agent 的两大灾难**：
   - **代码维护灾难**：主循环里写几十个 `if tc.name == ... elif ...`，每次加工具都要改核心编排代码，极易引出 Bug。
   - **模型推理灾难**：100 个工具的 JSON Schema 每次对话都要白白吃掉上万 Prompt Tokens，首字延迟剧增，且大模型注意力被严重稀释，极易选错相似工具或填错参数。
2. **我的四层工程治理方案**：
   - **装饰器注册表消灭 `if/elif`**：在 `InProcessMCPServer` 和 `StdioMCPServer` 中实现 `@server.tool(name, description, parameters)` 装饰器，启动时 `MCPHub.warm_up()` 自动构建 `_tool_to_server: Dict[str, str]` 路由索引。执行工具统一收口为一行 `await mcp_hub.call_tool(tc.name, tc.arguments, ctx)`。
   - **参数化通用工具抽象**：不写 `get_shanghai_sales`、`get_beijing_sales` 等碎片工具，而是抽象为 1 个带严格护栏的 `query_erp_sql`。
   - **按专职 Agent 最小权限切片（Scoped Tool Filtering）**：`DataAnalyst` 调用 `mcp_hub.get_scoped_openai_tools` 时，**物理上只能拿到 `mcp-erp-mysql` 下的 2 个只读工具**，根本看不见建审批单或查知识库的工具；每个子 Agent 上下文里永远只有 1~2 个高内聚工具，又快又准且绝无越权可能。
   - **MCP 插件动态热插拔与全量审计**：前端可调用 `POST /api/v1/mcp/toggle` 随时禁用某个故障或维护中的 MCP Server，对应子 Agent 检测到 `scoped_tools` 为空后会自动标记 `status='disabled'` 优雅降级，不拖垮整体回答；且每次工具调用耗时、入参、调用角色均自动落库 MySQL `ai_mcp_audit_logs`。

---

### Q11：你在项目里手写了真实的 `stdio` 子进程 MCP 客户端与服务端（`ops_stdio_server.py`），请讲讲它的 JSON-RPC 2.0 握手与调用流程，以及你在 Windows / 异步并发下处理了哪些底层坑？

**【考察意图】** 区分“只会调现成 SDK 的调包侠”与“真正懂 MCP 底层传输协议的工程师”的杀手锏问题！

**【标准答案】**
1. **标准通信生命周期**：
   - 宿主进程通过 `asyncio.create_subprocess_exec(sys.executable, "ops_stdio_server.py", stdin=PIPE, stdout=PIPE, stderr=PIPE)` 拉起独立子进程（并在状态栏展示真实子进程 `PID`）。
   - **第一步握手**：发送 `{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {...}}\n`，校验协议版本 `2024-11-05` 与 `capabilities`。
   - **第二步发现**：发送 `method: "tools/list"` 拉取该子进程暴露的所有工具 `inputSchema`，缓存并自动转换成大模型认识的 OpenAI Function Calling `tools` 结构。
   - **第三步调用**：Agent 触发该工具时，发送 `method: "tools/call"`（携带 `name` 与 `arguments`），子进程在自己的内存注册表查表执行，返回 `content` 与 `structuredContent`。
2. **三个实打实解决的底层坑**：
   - **坑 1：Windows 编码乱码崩溃**：Windows 下 Python 子进程默认标准输入输出往往是 `GBK (cp936)`，主进程发 UTF-8 中文 JSON 过去会直接报解码错误或乱码。我在 `ops_stdio_server.py` 入口显式调用了 `sys.stdin.reconfigure(encoding="utf-8")` 和 `sys.stdout.reconfigure(encoding="utf-8")`，并在每次写完一行后强制 `sys.stdout.flush()` 防止缓冲区挂死。
   - **坑 2：并发协程读写同一管道串包**：当多个请求或并行 Tool Calls 同时往同一个子进程的 `stdin` 写、`stdout.readline()` 读时，帧响应顺序会错位。我在 `StdioMCPClientConnection` 中加了 `self._lock = asyncio.Lock()` 串行化单管道 RPC 读写，同时加了 `asyncio.wait_for(..., timeout=10.0)` 防子进程僵死。
   - **坑 3：子进程崩溃自愈与优雅退出**：每次调用前 `_ensure_started()` 检查 `self._proc.returncode is None`，若子进程意外挂掉会自动重新拉起并重做 `initialize` 握手；FastAPI `lifespan` 退出时调用 `mcp_hub.shutdown()` 先 `terminate()` 再超时 `kill()`，杜绝僵尸进程。

---

### Q12：企业里涉及改库存、发代金券这种高危动作，你的 Human-in-the-Loop（HITL）人工审批是怎么保证**防越权、防重复点击（幂等）、以及数据库一致性**的？

**【考察意图】** 考察传统后端工程基本功（RBAC、幂等性、数据库事务）与 AI 业务的结合。

**【标准答案】**
在 `enterprise-ai-project/backend/app/api/v1/hitl.py` 中，我做了四层保障：
1. **读写权限物理剥离**：AI Agent 挂载的 `propose_hitl_action` 工具**只有 `INSERT` 一条 `status='PENDING'` 待审批提案的权限**，AI 根本没有任何能直接 `UPDATE biz_warehouse_inventory` 的工具。
2. **RBAC 强制管理员鉴权**：审批执行接口 `POST /api/v1/hitl/decide` 挂载了 FastAPI 依赖注入 `Depends(require_admin)`。当前端切换为 `analyst`（普通业务员）点击批准按钮时，后端直接返回 `HTTP 403 Forbidden`。
3. **状态机幂等保护**：进入事务后先校验 `if item.status != "PENDING": raise HTTPException(400, "审批单已处于终态，请勿重复操作")`，防止管理员连点两次导致双倍调拨库存或双倍发券。
4. **MySQL 单事务原子联动**：在同一个 `with SessionLocal() as db:` 数据库事务中，同时完成：① 修改审批单状态为 `APPROVED` 并记录审批人 `reviewer_id` 与时间；② 扣减上海总仓 `stock_qty -= qty`；③ 增加深圳缺货仓 `stock_qty += qty` 并冲减积压缺货单 `backlog_orders`；④ 写入 `effect_log` 审计回执，最后统一 `db.commit()`，任何一步异常自动回滚。

---

## 模块五：全栈流式通信（POST + SSE）、异步网关与 LLMOps 评测（`common/` & 生产版）

### Q13：前端做大模型打字机流式渲染，为什么不用浏览器原生 `EventSource` 或 `WebSocket`，而是自己用 `fetch + ReadableStream` 写 SSE 解析器？你怎么处理中文跨 TCP 分片乱码和粘包/半包的？

**【考察意图】** AI 全栈开发必考前端硬核题！

**【标准答案】**
1. **技术选型原因**：
   - **不用原生 `EventSource`**：它只支持 `GET` 请求，没法在 Body 里传长 Prompt、代码文件或复杂 JSON；且原生 `EventSource` 不支持自定义 `Authorization: Bearer <JWT>` 和 `X-User-Role` 请求头，也无法直接绑定 `AbortController` 优雅控制参数。
   - **不用 `WebSocket`**：AI 对话是典型的“一次请求 → 服务端持续单向下行推送”，使用标准 HTTP `POST + text/event-stream` 天然兼容现有的 Vite 代理、Nginx 网关、CORS 跨域、HTTP 鉴权中间件与无状态负载均衡，维护成本远低于长连接状态的 WebSocket。
2. **三大流式解析硬核细节（`sse.ts`）**：
   - **防多字节 UTF-8 中文跨包乱码**：一个汉字占 3 个 UTF-8 字节，TCP 分片很可能把第 1 个字节放在上一包末尾、后 2 个字节放在下一包开头。如果直接 `.decode(value)` 会出现 `` 乱码；必须实例化同一个 `TextDecoder('utf-8')` 并在循环中传 **`decoder.decode(value, { stream: true })`**，让解码器自动暂存末尾不完整的字节等到下一包拼齐再解码。
   - **防半包与粘包（双换行帧缓冲）**：一次 `reader.read()` 可能同时收到 3 个事件（粘包），也可能最后一个事件只传了一半（半包）。做法是 `buffer += decoded`，按 SSE 标准分隔符 `const frames = buffer.split('\n\n')`，然后执行 **`buffer = frames.pop() ?? ''`**——把数组最后一项（如果是完整帧切完则是空串 `""`，如果是半截帧则是未完文本）留回 `buffer` 等下一包拼接，前面的完整帧安全做 `JSON.parse`。
   - **主动中断平滑处理**：用户点击“⏹ 停止”触发 `abortRef.current.abort()` 时，`fetch` 会抛 `err.name === 'AbortError'`，捕获后将其分流到 `onComplete()` 而非 `onError()`，避免把用户正常取消当成系统报错弹窗。

---

### Q14：在 Python `asyncio` / FastAPI 异步后端里调大模型，怎么避免阻塞 Event Loop？特别是当上游开启真实 `stream=True` 时，你是怎么实现逐字透传并精确测出真实 `TTFT`（首字延迟）的？

**【考察意图】** 考察 Python 异步 I/O 底层机制与高并发性能意识。

**【标准答案】**
1. **非流式 Tool Calling 阶段**：如果直接在 `async def` 里运行同步的 `urllib.request.urlopen`，在等待大模型推理的 3~5 秒内整个单线程 Event Loop 会完全卡死，所有其他用户的请求都会排队假死。我使用 `await asyncio.to_thread(self._sync_post_json, payload)` 将阻塞 I/O 卸载到工作线程池。
2. **真实上游 `stream=True` 跨线程流式桥接（`EnterpriseLLMGateway.stream_synthesis`）**：
   - 为了不引入重型第三方依赖同时保持真异步流式，我采用了 **后台守护生产者线程 + 线程安全队列 `queue.Queue` + `loop.run_in_executor(None, q.get)`** 的桥接模式：
   - 生产者线程按行迭代上游 HTTPS 响应流中的 `data: {...}`，解析出 `choices[0].delta.content` 立即 `q.put(delta)`，遇到 `data: [DONE]` 放入哨兵 `None`；
   - 异步协程端非阻塞地从队列逐块取出文本并立刻 `yield {"event": "token", ...}`；同时 FastAPI `StreamingResponse` 显式返回响应头 **`X-Accel-Buffering: no`** 与 `Cache-Control: no-cache`，防止部署后被 Nginx 反向代理攒够缓冲区才吐给前端。
3. **真实 `TTFT`（Time To First Token）采集**：
   - `LLMTraceRecorder` 在请求进入 `run_chat_stream` 时启动高精度 `time.perf_counter()`；当 `stream_synthesis` 吐出**第 1 个非空文本块**的瞬间调用 `tracer.mark_first_token()` 锁定 `ttft_ms`（仅在首次调用时赋值），流结束时计算总耗时 `latency_ms`，一并落库 MySQL `ai_chat_messages` 供 LLMOps 看板聚合均值。

---

### Q15：大模型应用不是“写完 Prompt 能跑通 Demo”就结束了。上线后你怎么监控质量、收集线上问题，以及验证你改了代码/Prompt 后系统没有退化？

**【考察意图】** 考察 LLMOps 工程闭环思维（很多候选人完全答不上来的一道拉开档次题）。

**【标准答案】**
我在 `enterprise-ai-project` 中构建了**“可观测埋点 → 线上 BadCase 回流 → 黄金数据集自动化回归评测”**的完整 LLMOps 闭环：
1. **全链路 Trace 与审计埋点**：HTTP 中间件统一生成 `X-Trace-Id` 贯穿整个会话消息表 `ai_chat_messages` 与 MCP 工具审计表 `ai_mcp_audit_logs`，实时统计平均 `TTFT`、端到端耗时、Token 消耗以及各 MCP 工具调用成功率（`GET /api/v1/eval/dashboard`）。
2. **用户反馈与 BadCase 自动回流池**：每条 AI 回复支持前端一键点赞/点踩（`POST /api/v1/chat/feedback`）。一旦用户点踩（`rating = -1`），该消息连同其当时的 `trace_id`、调用了哪些工具、命中了哪些 RAG 切片自动进入 LLMOps 面板的 **BadCase 待复盘池**。
3. **Golden Dataset 黄金基准评测集（`eval_service.py`）**：把线上典型红线场景沉淀为一键可跑的自动化回归套件（`POST /api/v1/eval/run`），每次修改分词算法、RRF 参数或护栏规则后自动跑 6 项硬核断言：
   - `EVAL-01`：高危 `DROP TABLE` 词法护栏拦截测试；
   - `EVAL-02`：系统聊天隐私表白名单越界拦截测试；
   - `EVAL-03`：MySQL `START TRANSACTION READ ONLY` 内核物理禁写实测；
   - `EVAL-04`：Hybrid RAG 核心调拨制度 Top-1 召回准确度校验；
   - `EVAL-05`：Pre-filtering 跨部门机密文档（`OPS` vs `Admin` 对 `DOC-03`）隔离校验；
   - `EVAL-06`：Prompt 越狱指令拦截 + 真实 `stdio` 子进程 MCP JSON-RPC 2.0 握手连通性实测。
   每次评测的通过率、耗时与失败明细都会持久化进 `ai_eval_runs` 表追踪趋势。如果进一步扩展生成质量评估，还会接入 **LLM-as-a-Judge / RAGAS**（评估 Faithfulness 忠实度、Answer Relevancy 答案相关性与 Context Precision）。

---

## 模块六：架构师压力追问 —— 现有项目的边界与大规模生产演进方案

> **面试官终极追问：“你这套项目设计得很完整，但如果业务量涨到日活百万、知识库涨到 50 万篇 PDF、并发 QPS 上千，你现在的代码哪里会先扛不住？你会怎么升级？”**

**【满分破局思路：坦诚指出当前轻量级取舍 + 给出清晰演进路线，展现架构视野】**

1. **瓶颈一：内存级 `HybridRAGEngine` 重建索引与单机内存上限**
   - *现状*：目前为了零外部重依赖开箱即跑，切片加载在 Python 进程内存中计算 BM25 与 Bi-gram 余弦，热入库时全量 `_rebuild_index()`，在几千切片内是毫秒级，但到 50 万文档会撑爆内存且多 Worker 索引不一致。
   - *演进*：拆出异步文档解析管线（文件上传 OSS → Kafka/Celery 队列 → 版面解析 + 父子切片 → `bge-m3` 同时产出稠密向量与稀疏权重），存储层切至 **Elasticsearch + Milvus（或 PostgreSQL `pgvector` + `pg_search`）** 做分布式带 `dept_id` 标量索引的混合召回，并在 RRF 粗排 Top-20 后增加一层 **`bge-reranker-v2-m3` Cross-Encoder 精排** 取 Top-4。

2. **瓶颈二：正则级 SQL 与 Prompt 护栏存在变形绕过可能**
   - *现状*：当前使用正则匹配高危关键字与越狱句式，响应极快（微秒级），但面对复杂 SQL 注释变形、编码混淆或婉转的多轮越狱话术可能漏防。
   - *演进*：Text-to-SQL 升级为 **`sqlglot` AST 抽象语法树解析器**，精确提取 AST 中所有 `Table` 节点做严格白名单比对，并配合 MySQL 独立低权限数据库账号（从数据库账号层面仅 `GRANT SELECT ON enterprise_ai_prod.biz_*`）；Prompt 注入护栏升级为“规则快速初筛 + 轻量级安全分类小模型（如 Qwen-Guard / Llama-Guard）异步前置拦截”。

3. **瓶颈三：单个 `stdio` MCP 子进程受 `asyncio.Lock()` 串行限制**
   - *现状*：`mcp-ops-stdio` 目前是单子进程通过 `asyncio.Lock()` 串行收发 JSON-RPC 帧，高并发工具调用时会排队。
   - *演进*：短平快方案是改造 JSON-RPC 客户端支持基于 `id` 字段的异步 `Future` 多路复用或维护 `stdio` 子进程池；云原生方案是将外部 MCP Server 升级为 **MCP Streamable HTTP / SSE 独立微服务集群**，通过内网网关水平扩缩容。

4. **瓶颈四：单进程内存会话与长时任务断连恢复**
   - *现状*：`01~04` 的 `MiniApp` 采用单进程内存与 `Connection: close`，适合轻量服务；一旦浏览器刷新，正在跑的 SSE 流就会中断。
   - *演进*：全面采用 `enterprise-ai-project` 的 **FastAPI + Gunicorn/Uvicorn 多 Worker + Redis 分布式会话/限流状态**；对于耗时超过 30 秒的重度多智能体研究或代码修复任务，引入后台任务队列 + **SSE `Last-Event-ID` 断点续传（以 Redis Stream 缓存事件流）**，即使前端刷新页面也能无缝接上实时进度。

