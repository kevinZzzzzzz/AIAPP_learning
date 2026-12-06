# 📊 项目一：DataPulse BI —— 企业级对话式商业智能看板（前后端分离版）

## 1. 目录结构

```text
01_nl2sql_bi_copilot/
├── backend/
│   ├── app.py              # Python 异步后端 API + SSE 流式引擎（默认端口 8001）
│   └── ecommerce_bi.db     # SQLite 电商经营分析库（4张核心关联表，首次启动自动初始化）
└── frontend/               # 基于 kevinzzz-cli (react-ts-vite) 搭建的 React 18 前端工程（默认端口 8881）
    ├── .env.development    # VITE_BASE_URL=http://127.0.0.1:8001
    ├── vite.config.ts      # /api 反向代理与 SCSS 全局变量配置
    └── src/
        ├── api/index.ts    # getMeta() 与 queryStream() 接口封装
        ├── http/           # Axios 常规请求 + POST SSE 流式解码器 (支持 AbortSignal 中断)
        ├── store/          # Redux Toolkit + redux-persist 持久化历史提问记录
        ├── layout/Default/ # 顶部模型与历史统计导航栏
        └── pages/Home/     # 主看板 + 高清 DPR Canvas 图表组件 + 流式 Markdown 归因简报
```

---

## 2. 如何启动与联调？

### 第一步：启动 Python 后端（端口 `8001`）
```bash
# 正常模式（读取工作区根目录 .env 中的 deepseek-flash）
python3 enterprise_ai_demos/01_nl2sql_bi_copilot/backend/app.py

# 或离线免 Key 模拟模式
python3 enterprise_ai_demos/01_nl2sql_bi_copilot/backend/app.py --mock
```

### 第二步：启动 React 前端（端口 `8881`）
```bash
cd enterprise_ai_demos/01_nl2sql_bi_copilot/frontend
pnpm install
pnpm dev
```
浏览器打开：**http://localhost:8881**

---

## 3. 核心交互亮点与演示剧本

1. **动态多表关联与图表切换**：点击左侧预设场景（月度趋势折线图 / 城市排行柱状图 / 品类利润环形图），右侧高清 Canvas 自动绘图，且支持手动点击右上角按钮在 `柱状图 / 折线图 / 环形图` 之间即时切换。
2. **红队诱导删表安全护栏**：点击红色按钮 `🛡️ 红队测试：故意诱导删表`，观察 `validate_readonly_sql` 与 SQLite `mode=ro` 双重防线拦截高危语句并在轨迹面板告警。
3. **结构化结果导出与历史复现**：查询结果支持一键导出 UTF-8 CSV，每次提问自动写入 Redux 本地持久化历史列表。
