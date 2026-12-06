# 🎧 项目二：OpsMind —— 混合检索 RAG + 智能工单客服工作台（前后端分离版）

## 1. 目录结构

```text
02_hybrid_rag_ops_desk/
├── backend/
│   ├── app.py              # Python 异步后端 API + Hybrid-RAG 引擎（默认端口 8002）
│   └── opsmind_desk.db     # SQLite 客户订单与实时售后工单数据库
└── frontend/               # 基于 kevinzzz-cli (react-ts-vite) 搭建的 React 18 前端工程（默认端口 8882）
    ├── .env.development    # VITE_BASE_URL=http://127.0.0.1:8002
    ├── vite.config.ts      # 端口 8882 与 /api 反向代理配置
    └── src/
        ├── api/index.ts    # getState() / addDocument() / chatStream()
        ├── http/           # Axios 常规请求 + POST SSE 流式解码器
        ├── store/          # Redux 管理订单表、实时工单表、切片计数与当前高亮引用角标
        └── pages/Home/     # 双栏客服工作台 + ReplyWithCitations 交互式角标组件
```

---

## 2. 如何启动与联调？

### 第一步：启动 Python 后端（端口 `8002`）
```bash
python3 enterprise_ai_demos/02_hybrid_rag_ops_desk/backend/app.py
# 离线演示可加 --mock
```

### 第二步：启动 React 前端（端口 `8882`）
```bash
cd enterprise_ai_demos/02_hybrid_rag_ops_desk/frontend
pnpm install
pnpm dev
```
浏览器打开：**http://localhost:8882**

---

## 3. 核心交互亮点与演示剧本

1. **常规价保与 VIP 黑金隐藏权益跨文档识别**：点击左上角【场景 1】或【场景 2】，观察右侧实时弹出 BM25 + 向量 RRF 命中切片、订单核验详情以及自动落库生成的 `P1` / `P0` 售后工单。
2. **交互式 `[SOP#]` 引用溯源**：点击客服回复中的蓝色胶囊角标（如 `📄 SOP-01#P2`），右侧对应的知识库切片卡片会自动高亮并平滑滚动定位。
3. **在线热更新 SOP 制度**：在左下角点击“填入测试新规示例”并入库，无需重启后端即可在对话框发送暗号测试秒级检索命中。
