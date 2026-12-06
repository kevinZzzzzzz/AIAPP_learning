# 🚀 企业级 AI 应用全栈实战演练场（前后端分离版 · 总览与联调指南）

本目录包含 **3 个大厂核心场景的企业级 AI 全栈项目**，已完成彻底的 **前后端分离架构改造**：
- **后端（`backend/`）**：保持原有零依赖异步 HTTP + `POST SSE` 流式引擎与全部接口契约不变，默认读取工作区根目录 `.env` 中的 `deepseek-flash`（具备智能网关自适应容错）。
- **前端（`frontend/`）**：基于本地 `kevinzzz-cli` 脚手架中的 **`react-ts-vite`** 模板（React 18 + TypeScript + Vite + Redux Toolkit + React Router v6 + SCSS）独立搭建，并补充了完整的架构、协议与状态管理注释。

---

## 📂 前后端分离目录结构

```text
enterprise_ai_demos/
├── README.md                              # 👈 总览架构与前后端分离联调指南
├── run_all_hub.py                         # 一键启动总控门户(8000) + 三个后端(8001~8003)，支持 --with-fe 同时启动前端
├── common/
│   ├── llm_client.py                      # DeepSeek 客户端（Tool Calling、SSE 流式、模型名自适应降级）
│   └── web_server.py                      # 轻量级异步 HTTP + POST SSE 服务端框架（内置 CORS 跨域响应头）
│
├── 01_nl2sql_bi_copilot/                  # 📊 项目一：DataPulse 对话式商业智能看板
│   ├── README.md
│   ├── backend/
│   │   ├── app.py                         # Python 后端 API + SSE 服务 (Port 8001)
│   │   └── ecommerce_bi.db                # SQLite 电商 4 表业务库（首次启动自动生成）
│   └── frontend/                          # kevinzzz-cli (react-ts-vite) 前端工程 (Port 8881)
│
├── 02_hybrid_rag_ops_desk/                # 🎧 项目二：OpsMind 混合检索 RAG + 智能工单工作台
│   ├── README.md
│   ├── backend/
│   │   ├── app.py                         # Python 后端 API + SSE 服务 (Port 8002)
│   │   └── opsmind_desk.db                # SQLite 客户订单与实时售后工单库
│   └── frontend/                          # kevinzzz-cli (react-ts-vite) 前端工程 (Port 8882)
│
└── 03_multi_agent_pr_guardian/            # 🛡️ 项目三：CodeHelm 多智能体代码审计与沙箱自愈流水线
    ├── README.md
    ├── backend/
    │   └── app.py                         # Python 后端 API + SSE 服务 (Port 8003)
    └── frontend/                          # kevinzzz-cli (react-ts-vite) 前端工程 (Port 8883)
```

👉 **各子项目独立说明文档**：
1. [01. DataPulse 对话式商业智能看板说明文档](./01_nl2sql_bi_copilot/README.md)
2. [02. OpsMind 混合检索 RAG 智能工单系统说明文档](./02_hybrid_rag_ops_desk/README.md)
3. [03. CodeHelm 多智能体代码审计与自愈流水线说明文档](./03_multi_agent_pr_guardian/README.md)

---

## 1. 端口规划一览（三套前后端可同时运行互不冲突）

| 项目 | 后端服务端口 | 前端开发端口 (`vite`) | 核心技术闭环 |
| :--- | :--- | :--- | :--- |
| **总控门户** | `http://127.0.0.1:8000` | — | 一键导航跳转全部前后端实例 |
| **01. DataPulse BI** | `http://127.0.0.1:8001` | `http://localhost:8881` | 自然语言 → 探查 Schema → SQL 正则护栏 + `mode=ro` 物理只读 → 自愈重写 → 动态高清 Canvas 图表 + 流式洞察 |
| **02. OpsMind 客服** | `http://127.0.0.1:8002` | `http://localhost:8882` | 客户诉求 → BM25 + Bi-gram 向量 RRF 融合检索 → 查订单核验黑金权益 → 写库建 P0 工单 → 可点击 `[SOP#]` 引用角标 |
| **03. CodeHelm 审计** | `http://127.0.0.1:8003` | `http://localhost:8883` | 缺陷源码 → 沙箱红队单测复现 → Security & Perf `asyncio.gather` 并发会诊 → Fixer 补丁 + 回归验收 100% PASS |

---

## 2. 快速启动指南

### 前置确认：根目录 `.env` 配置
项目自动向上查找 `/Users/kevinzzzzzzz/Documents/Code/AIAPP_learning/.env`：
```env
AI_API_KEY=sk-你的密钥
AI_BASE_URL=https://api.deepseek.com
AI_MODEL_NAME=deepseek-flash
```

### 方式 A：一键同时启动全部后端 + 全部 React 前端（最省心）
```bash
python3 enterprise_ai_demos/run_all_hub.py --with-fe
```
- 总控导航台：`http://127.0.0.1:8000`
- 三个独立 React 应用将自动监听：`http://localhost:8881`、`http://localhost:8882`、`http://localhost:8883`
- 如需离线免 API Key 压测全流程，追加 `--mock`：`python3 enterprise_ai_demos/run_all_hub.py --with-fe --mock`

### 方式 B：前后端独立分开启动（标准研发联调模式）

1. **启动任一项目的 Python 后端**：
   ```bash
   python3 enterprise_ai_demos/01_nl2sql_bi_copilot/backend/app.py --port 8001
   python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/backend/app.py --port 8002
   python3 enterprise_ai_demos/03_multi_agent_pr_guardian/backend/app.py --port 8003
   ```

2. **启动对应项目的 React 前端（基于 `kevinzzz-cli` 脚手架）**：
   ```bash
   # 项目一前端 (http://localhost:8881 -> 代理至 127.0.0.1:8001)
   cd enterprise_ai_demos/01_nl2sql_bi_copilot/frontend && pnpm dev

   # 项目二前端 (http://localhost:8882 -> 代理至 127.0.0.1:8002)
   cd enterprise_ai_demos/02_hybrid_rag_ops_desk/frontend && pnpm dev

   # 项目三前端 (http://localhost:8883 -> 代理至 127.0.0.1:8003)
   cd enterprise_ai_demos/03_multi_agent_pr_guardian/frontend && pnpm dev
   ```

---

## 3. 前端工程架构说明（`kevinzzz-cli` `react-ts-vite` 规范）

每个项目的 `frontend/` 均严格遵循 `kevinzzz-cli` 的分层架构：

- `vite.config.ts` & `.env.development`：配置 `@` 路径别名、全局 SCSS 变量自动注入及 `/api` 反向代理（无缝转发至对应 Python 后端）。
- `src/http/request.ts`：封装 Axios 实例与拦截器，兼容标准 REST JSON 响应。
- `src/http/sse.ts`：封装零第三方依赖的 `fetch(POST) + ReadableStream` SSE 帧解析器，支持跨 TCP 分片缓冲与 `AbortController` 主动停止生成。
- `src/api/index.ts`：统一管理各项目的 REST 接口与流式 SSE 调用方法，并挂载至 `window.$api`。
- `src/store/`：基于 `@reduxjs/toolkit` + `redux-persist` 实现全局模型状态、查询历史与流水线战绩持久化。
- `src/router/` & `src/layout/Default/`：React Router v6 路由懒加载（`LazyLoad`）与企业级顶部状态导航栏。
- `src/pages/Home/`：各业务核心交互页面与独立拆分的子组件（`ChartCanvas`、`ReplyWithCitations`、`DiffViewer` 等）。
