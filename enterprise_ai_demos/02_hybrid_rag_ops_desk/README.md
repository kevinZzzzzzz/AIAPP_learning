# 🎧 项目二：OpsMind —— 企业级混合检索 RAG + 智能工单执行工作台

## 1. 这个项目是做什么的？

**OpsMind** 复刻了京东、美团、SaaS 厂商内部正在全面普及的 **“Agentic RAG 智能客户成功工作台”**。

传统 RAG Demo 只能“搜一段文档给用户背书”，遇到真实售后诉求（比如“帮我看看我的订单能不能退差价，能退的话直接帮我办了”）就彻底束手无策。本项目将 **企业知识库混合检索（读制度）** 与 **业务系统工具调用（查订单 + 算金额 + 写数据库建工单）** 完整闭环打通！

### 核心技术亮点（为什么完美适配 DeepSeek？）
1. **自研零依赖 Hybrid Search（BM25 + 字符 N-gram 向量 + RRF 融合重排）**：
   - **真实工程痛点**：DeepSeek 官方 API 只提供对话模型（`deepseek-flash` / `deepseek-chat`），**没有开放 `/v1/embeddings` 向量接口**！如果直接照搬 OpenAI Embedding 教程会直接报 404。
   - **解决方案**：`HybridRAGEngine` 同时计算 **BM25 关键词精确匹配分**（擅长抓订单类型、专有名词、数字）与 **中文单双字 Bi-gram TF-IDF 余弦相似度分**（擅长模糊语义匹配），再用搜索引擎标准的 **RRF（Reciprocal Rank Fusion，倒数排名融合）** 公式重排：
     $$\text{RRF}(d) = \frac{1}{60 + \text{rank}_{\text{BM25}}(d)} + \frac{1}{60 + \text{rank}_{\text{Cosine}}(d)}$$
2. **多跳推理与防薅羊毛护栏**：
   - Agent 会先查 SOP 政策，再查订单数据库，把 **客户会员等级（普通 15 天 vs VIP 黑金 30 天价保）**、**购买距今天数**、**实付单价与商城现价差额** 交叉比对：符合条件才调用 `create_support_ticket` 落库建单，超期则严词礼貌拒绝，绝不乱退一分钱！
3. **在线热更新知识库**：支持在前端直接提交新制度文本，毫秒级切分重建索引，无需重启进程立刻生效。

---

## 2. 怎么运行？

```bash
# 方式 1：启动双栏可视化智能客服工作台（默认监听 8002 端口）
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/app.py

# 浏览器打开：
# http://127.0.0.1:8002

# 方式 2：终端命令行实测（自动跑通 VIP 黑金跨文档价保核准与建单）
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/app.py --cli

# 方式 3：离线免 API Key 压测模式
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/app.py --mock
```

---

## 3. 如何操作达到最佳演示效果？（4 大必试高光剧本）

打开 **http://127.0.0.1:8002**，先看右下角内置的 4 笔测试订单，然后依次点击左上角的 4 个场景按钮观察联动效果：

1. **剧本 A：常规价保自动核算与落库建单（点击“💰 场景 1”）**
   - 诉求：张伟订单 `ORD-20261129`（3 天前以 `¥4999` 买了 **2 台** 推理盒子，现价 `¥4599`）。
   - **预期效果**：右侧立即弹出命中的 `[SOP-01#P2]` 切片 → 调用 `get_order_detail` 查出买了 2 台 → 自动算出 `(4999 - 4599) × 2 = ¥800` → 自动调用 `create_support_ticket` 创建 `P1` 工单，右侧 **【SQLite 实时售后工单表】立刻多出一行 `¥800` 的新工单**！
2. **剧本 B：VIP 黑金隐藏权益跨文档识别（点击“👑 场景 2”）**
   - 诉求：王哲订单 `ORD-20261110` 已经买了 **22 天**（超过了普通 15 天价保线！）。
   - **预期效果**：Agent 查单发现王哲是 **`VIP黑金会员`**，结合 SOP 中“黑金会员价保延长至 30 天且工单享 P0 最高优响应”的规则，核准退差价 `¥400`，并创建一张红色高亮的 **`P0` 级工单**！
3. **剧本 C：超期防薅羊毛拦截（点击“🛑 场景 3”）**
   - 诉求：李娜订单 `ORD-20261005` 买了 **58 天** 还想退差价。
   - **预期效果**：Agent 严格守住公司资金红线，**绝不调用建单工具**，并在回复中引用 `[SOP-01#P2]` 解释已超 15 天价保期，同时贴心引用 `[SOP-02#P1]` 告知若麦克风硬件损坏仍享 365 天免费换新。
4. **剧本 D：在线热更新新规实测（左下角表单）**
   - 在左下角【在线热更新企业 SOP 知识库】填入标题：`双十二特别补贴政策`，正文：`凡在双十二期间咨询的老客户，只要报出暗号“AI全栈起飞”，客服可额外赠送一张 200 元算力代金券。` 点击入库。
   - 随后在聊天框输入：`你好，暗号：AI全栈起飞，请问有什么福利？` → 立即看到右侧检索命中刚刚添加的自定义切片并准确作答！

---

## 4. 如何跟前端对接？（API 接口契约与状态联动方案）

在企业真实前端项目中，这类“Copilot 工作台”通常是 **左侧聊天流 + 右侧业务看板/溯源抽屉** 的双栏布局。

### 接口 1：初始化获取订单列表与已建工单列表
- **请求**：`GET http://127.0.0.1:8002/api/state`
- **响应示例**：
  ```json
  {
    "model": "deepseek-flash",
    "chunk_count": 8,
    "state": {
      "orders": [ { "order_id": "ORD-20261129", "customer_name": "张伟", "vip_tier": "Gold黄金会员", ... } ],
      "tickets": [ { "ticket_id": "TK-1202-101", "order_id": "ORD-20261129", "priority": "P1", "refund_amount": 800.0, ... } ]
    }
  }
  ```

### 接口 2：在线热添加企业知识库文档
- **请求**：`POST http://127.0.0.1:8002/api/add_doc`
- **请求体**：`{ "title": "新规标题", "content": "分段正文内容..." }`
- **响应**：`{ "ok": true, "doc_id": "SOP-CUSTOM-9", "chunks_added": 2 }`

### 接口 3：智能客服流式对话与工单执行（POST + SSE）
- **请求**：`POST http://127.0.0.1:8002/api/chat_stream`
- **请求体**：`{ "message": "帮我查下订单 ORD-20261129 能不能退差价" }`
- **SSE 事件流字典**：

| `event` 名称 | `data` JSON 结构示例 | 前端 UI 联动动作 |
| :--- | :--- | :--- |
| `rag_hits` | `{"query": "...", "hits": [{"chunk_id": "SOP-01#P2", "title": "...", "content": "...", "rrf_score": 0.033, "bm25_score": 28.4, "cosine_score": 0.61}]}` | 在右侧“知识库引用抽屉”渲染命中的制度原文卡片及混合检索得分 |
| `tool_call` | `{"tool": "get_order_detail", "args": {"order_id": "..."}, "result": {"found": true, "order": {...}}}` | 在对话流中渲染折叠的“📦 已核验订单详情”状态胶囊 |
| `ticket_created` | `{"ok": true, "ticket_id": "TK-1202-101", "priority": "P0", "refund_amount": 400, "summary": "..."}` | **高光交互**：弹出 Toast 通知“已自动创建售后工单”，并在聊天气泡上方插入绿色工单回执卡片 |
| `token` | `{"text": "根据公司规定 [SOP-01#P2]..."}` | 打字机流式渲染客服回复；前端可用正则将 `\[SOP-[^\]]+\]` 渲染为可点击高亮角标 |
| `done` | `{"model": "deepseek-flash", "state": {"orders": [...], "tickets": [...]}}` | 用最新的 `data.state.tickets` 直接刷新右侧工单表格，无需再多发一次 GET 请求 |

### 前端将 `[SOP-01#P2]` 角标转换成交互式引用徽章的小技巧（React / Vue 通用）

```typescript
// 将模型回复中的 [SOP-01#P2] 自动高亮，鼠标悬停或点击即可定位到右侧对应的 rag_hits 卡片
export function highlightCitations(text: string): string {
  return text.replace(
    /\[(SOP-[A-Za-z0-9-#]+)\]/g,
    '<span class="citation-badge" data-chunk="$1">📄 $1</span>'
  );
}
```
