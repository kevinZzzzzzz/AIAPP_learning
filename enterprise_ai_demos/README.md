# 🚀 企业级 AI 应用全栈实战演练场（总览与前端对接全景指南）

本目录包含 **3 个当前大厂最核心、面试含金量最高、且前后端全链路彻底跑通的企业级 AI 应用项目**。
所有项目默认对接根目录 `.env` 中的 `deepseek-flash`，内置零依赖异步 HTTP + SSE 流式引擎，兼容 Python 3.9 ~ 3.12+。

---

## 📂 目录结构与子项目详细文档索引

```text
enterprise_ai_demos/
├── README.md                              # 👈 当前总览与前端通用对接手册
├── run_all_hub.py                         # 一键同时启动总控门户(8000) + 三个子项目(8001~8003)
├── common/
│   ├── llm_client.py                      # DeepSeek 客户端（支持 Tool Calling、SSE 流式、模型名自适应降级）
│   └── web_server.py                      # 轻量级异步 HTTP + POST SSE 服务端框架（内置 CORS 跨域头）
├── 01_nl2sql_bi_copilot/                  # 项目一：对话式商业智能与动态图表看板 (Port 8001)
│   ├── app.py
│   └── README.md                          # 📖 项目一详细原理、操作剧本与前端接口文档
├── 02_hybrid_rag_ops_desk/                # 项目二：混合检索 RAG + 自动工单客服工作台 (Port 8002)
│   ├── app.py
│   └── README.md                          # 📖 项目二详细原理、操作剧本与前端接口文档
└── 03_multi_agent_pr_guardian/            # 项目三：多智能体并发代码审计与沙箱修复流水线 (Port 8003)
    ├── app.py
    └── README.md                          # 📖 项目三详细原理、操作剧本与前端接口文档
```

👉 **点击查看各项目独立深度文档**：
1. [01. DataPulse 对话式商业智能看板说明文档](./01_nl2sql_bi_copilot/README.md)
2. [02. OpsMind 混合检索 RAG 智能工单系统说明文档](./02_hybrid_rag_ops_desk/README.md)
3. [03. CodeHelm 多智能体代码审计与自愈流水线说明文档](./03_multi_agent_pr_guardian/README.md)

---

## 1. 这三个项目分别是做什么的？

| 项目 | 对应真实公司产品形态 | 核心解决的工程问题 | 核心技术链路 |
| :--- | :--- | :--- | :--- |
| **01. DataPulse BI** | 阿里 QuickBI Copilot / 字节 ChatBI | 业务人员不懂 SQL，直接提问就能查库、画图、写归因周报，且**绝不能让 AI 误删生产库** | 自然语言 → 探查表结构 Tool → SQL 正则护栏 + `mode=ro` 物理只读 → SQL 报错自愈重写 → 图表 JSON 规格 + 流式洞察 |
| **02. OpsMind 客服** | 京东/美团智能售后工作台 | 纯聊天机器人只会背文档不会干活；这里把**查制度（RAG）**与**查订单、算差价、写数据库建工单**打通 | 客户诉求 → BM25 + N-gram 向量 RRF 混合检索 SOP → 查 SQLite 订单表 → 核验 VIP 黑金权益 → 写入工单表 → 带 `[SOP#]` 角标回复 |
| **03. CodeHelm 审计** | GitHub Copilot Workspace / Devin | 单个 Prompt 审代码容易漏看且改完跑不通；用**多专家并发审查 + 沙箱真跑单元测试验收**实现代码自愈 | 原始代码 → 先跑红队单测复现漏洞 → 安全专家 & 架构专家 `asyncio.gather` 并发会诊 → Fixer 生成补丁 → 子进程重跑单测直至 100% PASS |

---

## 2. 怎么运行？

### 前置确认：根目录 `.env` 配置
项目会自动向上查找 `/Users/kevinzzzzzzz/Documents/Code/AIAPP_learning/.env`：
```env
AI_API_KEY=sk-你的密钥
AI_BASE_URL=https://api.deepseek.com
AI_MODEL_NAME=deepseek-flash
```
> **容错说明**：客户端默认优先请求 `deepseek-flash`；若你直连的网关返回该模型名不存在（例如官方直连仅开放 `deepseek-chat`），`common/llm_client.py` 会自动无感切换为 `deepseek-chat` 重试并在终端提示，保证演示不中断。

### 方式 A：一键启动全部 Web 应用（最推荐）
在工作区根目录执行：
```bash
python3 enterprise_ai_demos/run_all_hub.py
```
浏览器打开总控导航页：**http://127.0.0.1:8000**（会自动同时挂载 `8001`、`8002`、`8003` 三个子系统）。

### 方式 B：单独启动某一个项目（Web 或 终端 CLI）
```bash
# 单独启动 Web 服务（支持 --port 自定义端口）
python3 enterprise_ai_demos/01_nl2sql_bi_copilot/app.py --port 8001
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/app.py --port 8002
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/app.py --port 8003

# 纯终端命令行模式（适合在控制台直接看每一步 Tool Call 与流式输出）
python3 enterprise_ai_demos/01_nl2sql_bi_copilot/app.py --cli
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/app.py --cli
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/app.py --cli

# 离线免 Token 压测模式（不消耗任何 API 额度，验证前后端全流程状态机）
python3 enterprise_ai_demos/run_all_hub.py --mock
```

---

## 3. 如何跟外部独立前端（React / Vue 3 / Next.js）对接？

这三个项目的后端 `common/web_server.py` **已经默认配置好全套 CORS 跨域响应头**（`Access-Control-Allow-Origin: *`），所以你用 Vite 启动自己的 React (`localhost:5173`) 或 Vue 项目时，**无需改一行后端代码即可直接联调**！

### 核心协议：为什么公司级 AI 应用都用 `POST + SSE`（而不是普通 JSON 或原生 `EventSource`）？
1. **为什么不用普通 `await res.json()`？**
   Agent 往往要经历“查表 → 调工具 → 总结”好几秒钟，等全部跑完再返回会让前端白屏转圈；用 SSE 可以**边执行边推送中间步骤卡片（轨迹可视化）+ 逐字打字机输出**。
2. **为什么不用浏览器自带的 `new EventSource(url)`？**
   原生 `EventSource` **只支持 `GET` 请求**（没法传大段代码、多轮对话数组，也不能自定义 `Authorization` 请求头）。因此大厂标准做法都是：**`fetch(url, { method: 'POST', body })` + `response.body.getReader()` 流式解码**。

### SSE 报文标准格式（三个项目完全统一）
后端每次推送一个事件块，以双换行 `\n\n` 分隔：
```text
event: <事件名称，例如 step / sql_result / rag_hits / token / done>
data: <单行 JSON 字符串>

```

### 可直接复制进 React / Vue 3 / TypeScript 项目的通用对接封装

把下面这个 `streamAgentSSE.ts` 复制到你的前端工程 `src/utils/streamAgentSSE.ts` 中，三个项目通用：

```typescript
export interface SSEHandlers {
  onEvent: (eventName: string, payload: any) => void;
  onError?: (err: Error) => void;
  onComplete?: () => void;
}

/**
 * 企业级通用 POST SSE 流式消费函数（零第三方库依赖，兼容 React / Vue3 / 原生 TS）
 */
export async function streamAgentSSE(
  url: string,
  body: Record<string, unknown>,
  handlers: SSEHandlers,
  signal?: AbortSignal // 支持用户点击“停止生成”按钮中断请求
): Promise<void> {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });

    if (!response.ok || !response.body) {
      throw new Error(`HTTP Error: ${response.status}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      // 按 SSE 标准分隔符 \n\n 切分完整事件帧，最后一段未收完的留在 buffer 等待下次拼接
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";

      for (const frame of frames) {
        if (!frame.trim()) continue;
        let eventName = "message";
        let dataRaw = "{}";

        for (const line of frame.split("\n")) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataRaw = line.slice(5).trim();
          }
        }

        const parsed = JSON.parse(dataRaw);
        if (eventName === "error") {
          throw new Error(parsed.message || "Agent 执行异常");
        }
        handlers.onEvent(eventName, parsed);
      }
    }

    handlers.onComplete?.();
  } catch (err: any) {
    if (err.name === "AbortError") return; // 用户主动取消
    handlers.onError?.(err instanceof Error ? err : new Error(String(err)));
  }
}
```

### Vite 开发环境反向代理配置参考（可选，`vite.config.ts`）
如果不想在前端代码里硬编码端口号，可以在 `vite.config.ts` 配置代理：
```typescript
export default defineConfig({
  server: {
    proxy: {
      "/bi-api":   { target: "http://127.0.0.1:8001", rewrite: p => p.replace(/^\/bi-api/, "") },
      "/ops-api":  { target: "http://127.0.0.1:8002", rewrite: p => p.replace(/^\/ops-api/, "") },
      "/helm-api": { target: "http://127.0.0.1:8003", rewrite: p => p.replace(/^\/helm-api/, "") },
    },
  },
});
```

---

## 4. 各项目具体事件字典与操作剧本

请点击进入对应子目录阅读每个项目的专属接口契约与分步演示指南：
- 📊 **[项目一 DataPulse BI 详细文档](./01_nl2sql_bi_copilot/README.md)**：查看 `sql_result` 动态图表协议与安全沙箱测试剧本
- 🎧 **[项目二 OpsMind RAG 工单系统详细文档](./02_hybrid_rag_ops_desk/README.md)**：查看 `rag_hits` / `ticket_created` 协议与在线热更新知识库接口
- 🛡️ **[项目三 CodeHelm 多智能体流水线详细文档](./03_multi_agent_pr_guardian/README.md)**：查看并发审计与 `fix_attempt` Diff 补丁流式协议
