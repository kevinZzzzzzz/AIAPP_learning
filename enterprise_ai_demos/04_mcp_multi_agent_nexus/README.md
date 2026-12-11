# 🌐 项目四：NexusFlow —— 企业级 MCP 插件总线 + 多专职 Agent 协同指挥中枢

本项目严格沿用 `enterprise_ai_demos` 的**前后端分离架构**（Python 异步 HTTP/SSE 后端 `:8004` + React 18 / TypeScript / Vite / Redux Toolkit 前端 `:8884`），将企业级 AI 应用开发中最核心的工程范式集中落地为一个可直接运行的完整系统。

---

## 1. 覆盖的主流 AI 应用架构与功能清单

| 核心工程模式 | 落地位置 | 解决的真实痛点 |
| --- | --- | --- |
| **工具注册表 + `@server.tool` 装饰器** | `backend/mcp_hub.py`、`ops_stdio_server.py` | 彻底消灭几十个 `if tc.name == ... elif ...` 硬编码分支；新增第 50 个工具无需改动 Agent 主循环一行代码 |
| **MCP 多传输层总线 (`inproc` + 真实 `stdio`)** | `backend/mcp_hub.py`、`backend/mcp_servers/ops_stdio_server.py` | 同时挂载进程内高速 MCP 服务与**独立 Python 子进程 JSON-RPC 2.0 (`stdin/stdout`) MCP 服务**，支持前端在线热插拔（启用/禁用任意插件） |
| **Supervisor + 3 专职 Agent 最小权限隔离** | `backend/app.py` (`NexusOrchestrator`) | 不再让单个大 Agent 背负所有工具：Supervisor 按意图动态路由，每个子 Agent 仅拿到自己获授权的 1~2 个 Scoped MCP 工具，省 Token 且防越权 |
| **`asyncio.gather` 多专家并发 + 实时遥测** | `backend/app.py` (`run_stream`) | 数据洞察专家、制度合规专家、供应链执行专家并发推进，通过异步队列实时向前端推送拓扑状态与 JSON-RPC 轨迹 |
| **Text-to-SQL 只读沙箱 + Generative UI** | `mcp-erp-sqlite` + `ChartCanvas.tsx` | 正则词法护栏 + SQLite `mode=ro` 物理只读隔离，后端自动下发图表规格驱动前端 Canvas 动态渲染柱状/折线/环形/表格 |
| **Hybrid RAG 混合检索 + 可点击引用溯源** | `HybridKnowledgeEngine` + `MarkdownWithCitations.tsx` | BM25 词项匹配 + 字符 Bi-gram 向量余弦相似度 RRF 融合排序，支持在线热更新 SOP 秒级重建索引，点击简报 `[DOC-xx]` 高亮原文 |
| **Human-in-the-Loop (HITL) 高危操作审批闸门** | `propose_ops_action` + `/api/hitl/decide` | 涉及跨仓库存调拨、资金赔付券等写操作时，Agent 仅能生成 `PENDING` 待审批单，须管理员在前端点击【批准执行】后才真实写库生效 |
| **多轮会话短期记忆 (Session Memory)** | `NexusOrchestrator.sessions` + Redux `sessionId` | 自动维护会话级上下文摘要，支持跨轮追问与前端一键重置新会话 |

---

## 2. 目录结构

```text
04_mcp_multi_agent_nexus/
├── README.md                              # 项目架构与运行指南
├── backend/
│   ├── app.py                             # Supervisor + 3 专职 Agent 编排引擎 & REST/SSE 服务 (:8004)
│   ├── mcp_hub.py                         # MCP 插件总线（装饰器注册表 + stdio JSON-RPC 2.0 客户端）
│   ├── nexus_enterprise.db                # SQLite 企业订单、仓储库存、SOP 知识库与 HITL 审批库（自动初始化）
│   └── mcp_servers/
│       └── ops_stdio_server.py            # 真实独立子进程 stdio JSON-RPC 2.0 MCP Server
└── frontend/                              # React 18 + TS + Vite + Redux Toolkit + SCSS (:8884)
    ├── vite.config.ts                     # 8884 端口配置，/api 反向代理至 127.0.0.1:8004
    └── src/
        ├── api/index.ts                   # REST + POST SSE 接口服务封装
        ├── http/                          # Axios 拦截器与 fetch ReadableStream SSE 帧解析器
        ├── store/                         # Redux Toolkit + redux-persist 会话与历史持久化
        └── pages/Home/                    # 多 Agent 拓扑指挥台、MCP 热插拔面板、HITL 审批中心、图表与溯源组件
```

---

## 3. 快速运行方式

### 方式一：前后端分离联调启动

**1. 启动 Python 后端（端口 `8004`）**
```powershell
# 使用根目录 .env 中的真实大模型运行：
python "enterprise_ai_demos/04_mcp_multi_agent_nexus/backend/app.py" --port 8004

# 若无 API Key，可加 --mock 启动离线全功能高仿真模式（依然真实拉起 stdio MCP 子进程与 SQLite/RAG）：
python "enterprise_ai_demos/04_mcp_multi_agent_nexus/backend/app.py" --port 8004 --mock
```

**2. 启动 React 前端（端口 `8884`）**
```powershell
cd "enterprise_ai_demos/04_mcp_multi_agent_nexus/frontend"
pnpm dev
```
浏览器打开：`http://localhost:8884`

### 方式二：终端 CLI 一键全链路自检
```powershell
python "enterprise_ai_demos/04_mcp_multi_agent_nexus/backend/app.py" --cli --mock
```

