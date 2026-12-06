# 🛡️ 项目三：CodeHelm —— 多智能体代码审计与沙箱自愈流水线（前后端分离版）

## 1. 目录结构

```text
03_multi_agent_pr_guardian/
├── backend/
│   └── app.py              # Python 多智能体并发编排 + 隔离沙箱 unittest 执行器（默认端口 8003）
└── frontend/               # 基于 kevinzzz-cli (react-ts-vite) 搭建的 React 18 前端工程（默认端口 8883）
    ├── .env.development    # VITE_BASE_URL=http://127.0.0.1:8003
    ├── vite.config.ts      # 端口 8883 与 /api 反向代理配置
    └── src/
        ├── api/index.ts    # getChallenges() 与 runPipeline() SSE 封装
        ├── http/           # Axios 常规请求 + POST SSE 流式解码器
        ├── store/          # Redux Toolkit 持久化统计累计通关率
        └── pages/Home/     # 4 阶段 Stepper + 双编辑器 + 双专家并发报告 + DiffViewer 补丁视图
```

---

## 2. 如何启动与联调？

### 第一步：启动 Python 后端（端口 `8003`）
```bash
python3 enterprise_ai_demos/03_multi_agent_pr_guardian/backend/app.py
# 离线演示可加 --mock
```

### 第二步：启动 React 前端（端口 `8883`）
```bash
cd enterprise_ai_demos/03_multi_agent_pr_guardian/frontend
pnpm install
pnpm dev
```
浏览器打开：**http://localhost:8883**

---

## 3. 核心交互亮点与演示剧本

1. **4 阶段流水线实时可视化**：顶部进度条随 SSE 事件自动推进（`1. 红队单测复现漏洞` → `2. Security + Perf 并发会诊` → `3. Fixer 生成补丁与沙箱回归` → `4. 100% PASS 闭环验收`）。
2. **双靶场切换与自由加 Bug 闯关**：支持一键切换“秒杀下单漏洞”与“财务对账引擎”，也可直接修改左侧 Python 代码测试多轮自愈重试。
3. **Git Diff 高亮与一键采纳补丁**：通关后可在底部切换查看 `Git Unified Diff` 或 `修复后完整源码`，并支持点击“✨ 一键采纳补丁至左侧编辑器”。
