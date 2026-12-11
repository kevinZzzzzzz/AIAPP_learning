"""
项目四：NexusFlow —— 企业级 MCP 插件总线 + 多专职 Agent 协同指挥中枢
========================================================================
覆盖主流企业级 AI 应用开发核心范式：
1. 工具注册表 + MCP（Model Context Protocol）插件化架构：
   - 彻底消灭几十个 `if / elif` 分支，所有工具通过 `@server.tool` 装饰器注册到 `MCPHub` 字典路由表。
   - 同时接入 `inproc` 进程内 MCP Server 与真实的 `stdio` 独立子进程 JSON-RPC 2.0 MCP Server！
   - 支持前端动态热插拔（随时启用/禁用任意 MCP Server，观察 Agent 权限隔离与优雅降级）。
2. Supervisor + 3 大专职 Agent 协同（Multi-Agent & Scoped Tools）：
   - `Supervisor`（总控规划路由）：结合多轮会话记忆（Session Memory）拆解子任务，动态激活所需专家。
   - `data_analyst`（数据洞察专家）：仅挂载 `mcp-erp-sqlite`（物理只读 `mode=ro` + SQL 安全护栏 + Generative UI 图表）。
   - `knowledge_rag`（合规知识专家）：仅挂载 `mcp-knowledge-rag`（BM25 + Bi-gram 向量 RRF 混合检索 + `[DOC-xx]` 溯源）。
   - `ops_executor`（供应链执行专家）：仅挂载 `mcp-ops-stdio`（真实子进程通信 + Human-in-the-Loop 高危动作人工审批）。
3. 并发执行与实时 SSE 全链路遥测：
   - 独立专职 Agent 通过 `asyncio.gather` + 异步事件队列并发推进，前端实时点亮拓扑图、渲染图表、弹出人工审批单。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
sys.path.insert(0, str(BASE_DIR.parent.parent))

from common import DeepSeekClient, LLMResponse, MiniApp, ToolCallItem  # noqa: E402
from mcp_hub import InProcessMCPServer, MCPHub, StdioMCPClientConnection  # noqa: E402

DB_PATH = BASE_DIR / "nexus_enterprise.db"
STDIO_SERVER_SCRIPT = BASE_DIR / "mcp_servers" / "ops_stdio_server.py"


# ======================== 1. 初始化企业经营数据库、知识库与审批表 ========================

INITIAL_SOPS = [
    (
        "DOC-01",
        "极端天气与物流履约 SLA 应急赔付规范",
        "供应链与客诉合规",
        "当区域分拨中心因暴雨/台风导致订单预计延误超过 12 小时（SLA 高风险）时：针对 VIP 客户每单发放 200 元算力/配件赔付代金券；"
        "单批次赔付预算超过 5000 元属于 HIGH 高风险资金操作，必须提交 Human-in-the-Loop 审批单，严禁系统自动划扣。",
    ),
    (
        "DOC-02",
        "安全库存红线与跨仓紧急调拨 SOP",
        "仓储调拨管理",
        "各城市核心仓的 AI 硬件（如 DeepEdge 推理服务器、VisionGlass 终端）当前库存低于安全库存（safety_stock）80% 或出现缺货积压单时，"
        "可从邻近高库存中心仓（上海华东总仓/杭州仓）发起跨仓紧急调拨（emergency_transfer），调拨量建议补足至安全库存的 1.5 倍，须经人工审批确认。",
    ),
    (
        "DOC-03",
        "企业云订阅续费率与大客户流失预警机制",
        "商业增长运营",
        "企业云订阅毛利率高达 75%，若某城市连续两月退单率高于 8% 或履约超时单激增，客户成功团队需在 24 小时内立项 P0 级客诉跟进工单，"
        "并联合解决方案架构师提供免费上门私有化巡检。",
    ),
    (
        "DOC-04",
        "MCP 插件权限最小化与数据安全红线",
        "AI 安全治理",
        "企业内部所有 AI Agent 必须遵循最小权限原则（Least Privilege）：数据分析 Agent 仅授予 SQLite mode=ro 物理只读连接；"
        "任何修改库存、发放资金券或创建 P0 事故单的工具必须隔离在独立运维 MCP 服务中，并强制接入人工审批闭环。",
    ),
]


def init_nexus_database(db_path: Path = DB_PATH) -> Dict[str, int]:
    """初始化 ERP 经营指标表、区域仓储库存表、SOP 知识库表与 HITL 人工审批表"""
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='regional_orders'")
    if not cur.fetchone():
        cur.executescript(
            """
            CREATE TABLE regional_orders (
                id INTEGER PRIMARY KEY,
                order_month TEXT NOT NULL,      -- YYYY-MM
                city TEXT NOT NULL,             -- 上海 / 深圳 / 北京 / 杭州 / 广州 / 成都
                category TEXT NOT NULL,         -- AI推理硬件 / 企业云订阅 / 智能协作终端
                customer_tier TEXT NOT NULL,    -- VIP / Enterprise / Standard
                status TEXT NOT NULL,           -- completed / delayed / refunded
                revenue REAL NOT NULL,
                profit REAL NOT NULL
            );

            CREATE TABLE warehouse_inventory (
                id INTEGER PRIMARY KEY,
                city TEXT NOT NULL,
                sku_name TEXT NOT NULL,
                category TEXT NOT NULL,
                stock_qty INTEGER NOT NULL,
                safety_stock INTEGER NOT NULL,
                backlog_orders INTEGER NOT NULL
            );

            CREATE TABLE sop_documents (
                doc_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE hitl_approvals (
                id TEXT PRIMARY KEY,
                action_type TEXT NOT NULL,
                target TEXT NOT NULL,
                amount_or_qty REAL NOT NULL,
                reason TEXT NOT NULL,
                risk_level TEXT NOT NULL,
                status TEXT NOT NULL,           -- PENDING / APPROVED / REJECTED
                created_at TEXT NOT NULL,
                decided_at TEXT
            );
            """
        )

        rng = random.Random(202604)
        cities = ["上海", "深圳", "北京", "杭州", "广州", "成都"]
        city_w = [0.25, 0.24, 0.20, 0.13, 0.10, 0.08]
        cats = [
            ("AI推理硬件", 6800.0, 0.42),
            ("企业云订阅", 15800.0, 0.76),
            ("智能协作终端", 1999.0, 0.50),
        ]
        months = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
        tiers = ["VIP", "Enterprise", "Standard"]

        orders_rows = []
        oid = 1
        for m_idx, m in enumerate(months):
            for _ in range(42 + m_idx * 10):
                city = rng.choices(cities, weights=city_w, k=1)[0]
                cat_name, base_price, margin = rng.choice(cats)
                tier = rng.choices(tiers, weights=[0.28, 0.37, 0.35], k=1)[0]
                # 刻意在深圳制造较高的 delayed 履约延迟单，便于多 Agent 联动发现异常
                if city == "深圳":
                    status = rng.choices(["completed", "delayed", "refunded"], weights=[0.72, 0.21, 0.07], k=1)[0]
                else:
                    status = rng.choices(["completed", "delayed", "refunded"], weights=[0.89, 0.05, 0.06], k=1)[0]
                qty = rng.randint(1, 4)
                rev = round(base_price * qty * rng.uniform(0.9, 1.15), 2)
                prof = round(rev * margin, 2)
                orders_rows.append((oid, m, city, cat_name, tier, status, rev, prof))
                oid += 1

        cur.executemany("INSERT INTO regional_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)", orders_rows)

        inv_rows = [
            (1, "上海", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 145, 60, 2),
            (2, "深圳", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 18, 65, 29),
            (3, "北京", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 72, 55, 4),
            (4, "杭州", "VisionGlass 智能协作终端", "智能协作终端", 210, 80, 0),
            (5, "深圳", "VisionGlass 智能协作终端", "智能协作终端", 34, 75, 19),
            (6, "广州", "VisionGlass 智能协作终端", "智能协作终端", 64, 60, 6),
        ]
        cur.executemany("INSERT INTO warehouse_inventory VALUES (?, ?, ?, ?, ?, ?, ?)", inv_rows)

        now_str = "2026-12-01 09:00:00"
        cur.executemany(
            "INSERT INTO sop_documents VALUES (?, ?, ?, ?, ?)",
            [(d[0], d[1], d[2], d[3], now_str) for d in INITIAL_SOPS],
        )
        conn.commit()

    counts = {
        t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("regional_orders", "warehouse_inventory", "sop_documents", "hitl_approvals")
    }
    conn.close()
    return counts


# ======================== 2. 混合检索 Hybrid RAG 引擎（BM25 + Bi-gram 向量 RRF） ========================

class HybridKnowledgeEngine:
    """零外部依赖的企业制度混合检索引擎：结合词项匹配（BM25）与字符 Bi-gram 语义向量余弦相似度，通过 RRF 融合排序"""

    def __init__(self, db_path: Path = DB_PATH):
        self.db_path = db_path
        self.docs: List[Dict[str, str]] = []
        self.doc_tokens: List[List[str]] = []
        self.doc_vecs: List[Counter] = []
        self.idf: Dict[str, float] = {}
        self.avg_dl: float = 1.0
        self.reload()

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        lowered = text.lower()
        en_words = re.findall(r"[a-z0-9_]+", lowered)
        zh_chars = re.findall(r"[\u4e00-\u9fff]", lowered)
        zh_bigrams = [zh_chars[i] + zh_chars[i + 1] for i in range(len(zh_chars) - 1)]
        return en_words + zh_chars + zh_bigrams

    def reload(self) -> None:
        conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT doc_id, title, category, content, updated_at FROM sop_documents ORDER BY doc_id").fetchall()
        conn.close()

        self.docs = [dict(r) for r in rows]
        self.doc_tokens = [self._tokenize(f"{d['title']} {d['category']} {d['content']}") for d in self.docs]
        n_docs = max(len(self.docs), 1)
        self.avg_dl = sum(len(t) for t in self.doc_tokens) / n_docs if self.doc_tokens else 1.0

        df: Counter = Counter()
        for toks in self.doc_tokens:
            for tok in set(toks):
                df[tok] += 1
        self.idf = {tok: math.log(1.0 + (n_docs - freq + 0.5) / (freq + 0.5)) for tok, freq in df.items()}
        self.doc_vecs = [Counter(toks) for toks in self.doc_tokens]

    @staticmethod
    def _cosine(c1: Counter, c2: Counter) -> float:
        if not c1 or not c2:
            return 0.0
        dot = sum(v * c2.get(k, 0) for k, v in c1.items())
        n1 = math.sqrt(sum(v * v for v in c1.values()))
        n2 = math.sqrt(sum(v * v for v in c2.values()))
        return dot / (n1 * n2) if n1 and n2 else 0.0

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        if not self.docs:
            return []
        q_toks = self._tokenize(query)
        q_vec = Counter(q_toks)
        k1, b = 1.5, 0.75

        bm25_scores: List[Tuple[int, float]] = []
        vec_scores: List[Tuple[int, float]] = []

        for idx, toks in enumerate(self.doc_tokens):
            tf = Counter(toks)
            dl = max(len(toks), 1)
            score = 0.0
            for qt in set(q_toks):
                if qt not in tf:
                    continue
                idf = self.idf.get(qt, 0.1)
                f = tf[qt]
                score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / self.avg_dl))
            bm25_scores.append((idx, score))
            vec_scores.append((idx, self._cosine(q_vec, self.doc_vecs[idx])))

        bm25_ranked = [idx for idx, _ in sorted(bm25_scores, key=lambda x: x[1], reverse=True)]
        vec_ranked = [idx for idx, _ in sorted(vec_scores, key=lambda x: x[1], reverse=True)]

        # Reciprocal Rank Fusion (RRF) 融合重排
        rrf_k = 20
        fused: List[Dict[str, Any]] = []
        for idx, doc in enumerate(self.docs):
            r_bm25 = bm25_ranked.index(idx) + 1
            r_vec = vec_ranked.index(idx) + 1
            rrf_score = round(1.0 / (rrf_k + r_bm25) + 1.0 / (rrf_k + r_vec), 4)
            fused.append(
                {
                    "doc_id": doc["doc_id"],
                    "title": doc["title"],
                    "category": doc["category"],
                    "content": doc["content"],
                    "rrf_score": rrf_score,
                    "bm25_rank": r_bm25,
                    "vector_rank": r_vec,
                }
            )
        fused.sort(key=lambda x: x["rrf_score"], reverse=True)
        return fused[: max(1, min(top_k, 5))]

    def ingest_doc(self, title: str, category: str, content: str) -> Dict[str, Any]:
        conn = sqlite3.connect(str(self.db_path))
        cur = conn.cursor()
        count = cur.execute("SELECT COUNT(*) FROM sop_documents").fetchone()[0]
        doc_id = f"DOC-{count + 1:02d}"
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            "INSERT INTO sop_documents VALUES (?, ?, ?, ?, ?)",
            (doc_id, title.strip(), category.strip() or "自定义制度", content.strip(), now_str),
        )
        conn.commit()
        conn.close()
        self.reload()
        return {"doc_id": doc_id, "title": title, "category": category, "total_docs": len(self.docs)}


# ======================== 3. SQL 安全护栏与构建 3 大 MCP Servers ========================

FORBIDDEN_SQL_RE = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|CREATE|VACUUM)\b",
    re.IGNORECASE,
)


def validate_readonly_sql(sql: str) -> str:
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("SQL 不能为空")
    if ";" in cleaned:
        raise ValueError("安全护栏拦截：禁止多语句 SQL 查询")
    first = cleaned.split(None, 1)[0].upper()
    if first not in ("SELECT", "WITH"):
        raise ValueError(f"安全护栏拦截：仅允许 SELECT/WITH 只读查询（检测到 {first}）")
    hit = FORBIDDEN_SQL_RE.search(cleaned)
    if hit:
        raise ValueError(f"安全护栏拦截：检测到禁止关键字 `{hit.group(1)}`")
    return cleaned


def build_enterprise_mcp_hub(rag_engine: HybridKnowledgeEngine) -> MCPHub:
    """构建并挂载 3 个独立的 MCP Server（2 个进程内高速 Server + 1 个真实 stdio 子进程 Server）"""
    hub = MCPHub()

    # ---------- MCP Server 1: ERP 只读经营数据服务 ----------
    erp_srv = InProcessMCPServer(
        server_id="mcp-erp-sqlite",
        title="ERP 经营与仓储数据服务",
        description="提供 regional_orders 与 warehouse_inventory 物理只读 SQL 查询及图表规格生成",
    )

    @erp_srv.tool(
        name="inspect_erp_schema",
        description="查看 ERP 数据库中经营订单表与仓储库存表的 DDL 字段结构及 2 行真实采样数据。",
        parameters={"type": "object", "properties": {}},
    )
    def inspect_erp_schema(_: Dict[str, Any]) -> Dict[str, Any]:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cur = conn.cursor()
        parts = []
        for tname in ("regional_orders", "warehouse_inventory"):
            ddl = cur.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tname,)).fetchone()[0]
            sample = cur.execute(f"SELECT * FROM {tname} LIMIT 2").fetchall()
            cols = [d[0] for d in cur.description]
            parts.append(f"表 `{tname}`:\n{ddl}\n列: {cols} -> 采样: {sample}")
        conn.close()
        return {"schema_summary": "\n\n".join(parts)}

    @erp_srv.tool(
        name="query_erp_sql",
        description="对 regional_orders 或 warehouse_inventory 执行只读 SELECT 查询，并声明前端可视化图表规格。",
        parameters={
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "SQLite 只读 SELECT 语句"},
                "chart_type": {"type": "string", "enum": ["bar", "line", "donut", "table"], "description": "图表形态"},
                "chart_title": {"type": "string", "description": "图表标题"},
                "x_key": {"type": "string", "description": "横轴字段别名"},
                "y_key": {"type": "string", "description": "纵轴数值字段别名"},
            },
            "required": ["sql", "chart_type", "chart_title", "x_key", "y_key"],
        },
    )
    def query_erp_sql(args: Dict[str, Any]) -> Dict[str, Any]:
        conn = None
        try:
            safe_sql = validate_readonly_sql(str(args.get("sql") or ""))
            conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            rows = [dict(r) for r in cur.execute(safe_sql).fetchmany(40)]
            cols = [d[0] for d in cur.description] if cur.description else []
            x_key = str(args.get("x_key") or (cols[0] if cols else ""))
            y_key = str(args.get("y_key") or (cols[1] if len(cols) > 1 else (cols[0] if cols else "")))
            return {
                "ok": True,
                "sql": safe_sql,
                "columns": cols,
                "rows": rows,
                "chart": {
                    "type": args.get("chart_type") or "bar",
                    "title": args.get("chart_title") or "ERP 经营数据分析",
                    "x_key": x_key,
                    "y_key": y_key,
                },
            }
        except Exception as exc:
            return {"ok": False, "sql": str(args.get("sql") or ""), "error": str(exc)}
        finally:
            if conn:
                conn.close()

    # ---------- MCP Server 2: Hybrid RAG 企业知识合规服务 ----------
    rag_srv = InProcessMCPServer(
        server_id="mcp-knowledge-rag",
        title="SOP 合规知识库混合检索服务",
        description="提供 BM25 + Bi-gram 向量 RRF 融合检索，返回带 [DOC-xx] 引用编号的企业制度原文",
    )

    @rag_srv.tool(
        name="search_enterprise_sop",
        description="混合检索公司应急赔付标准、安全库存跨仓调拨规范、大客户流失预警与 AI 安全治理 SOP。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索关键词或业务问题，如：暴雨延误赔付标准 跨仓调拨"},
                "top_k": {"type": "integer", "description": "返回最相关的制度条数（默认 3）"},
            },
            "required": ["query"],
        },
    )
    def search_enterprise_sop(args: Dict[str, Any]) -> Dict[str, Any]:
        q = str(args.get("query") or "")
        top_k = int(args.get("top_k") or 3)
        hits = rag_engine.search(q, top_k=top_k)
        return {"query": q, "hits": hits}

    # ---------- MCP Server 3: 真实 stdio 子进程供应链运维与 HITL 审批服务 ----------
    ops_stdio_srv = StdioMCPClientConnection(
        server_id="mcp-ops-stdio",
        title="供应链天气与高危动作审批服务 (stdio 子进程)",
        description="独立 Python 子进程通过标准 stdin/stdout JSON-RPC 2.0 通信：查物流天气、发起待人工审批动作提案",
        script_path=STDIO_SERVER_SCRIPT,
    )

    hub.register_server(erp_srv)
    hub.register_server(rag_srv)
    hub.register_server(ops_stdio_srv)
    return hub


# ======================== 4. Supervisor + 3 大专职子 Agent 编排中枢 ========================

AGENT_PROFILES: Dict[str, Dict[str, Any]] = {
    "data_analyst": {
        "id": "data_analyst",
        "name": "DataAnalyst 数据洞察专家",
        "icon": "📊",
        "allowed_servers": ["mcp-erp-sqlite"],
        "system_prompt": (
            "你是专职 ERP 数据洞察专家，仅拥有 `mcp-erp-sqlite` 下的只读数据工具。\n"
            "1. 先调用 `inspect_erp_schema` 了解 `regional_orders` 与 `warehouse_inventory` 表结构。\n"
            "2. 再调用 `query_erp_sql` 查询真实数据并指定合适的图表规格（bar/line/donut/table）。若 SQL 报错请根据错误修正重写。\n"
            "3. 拿到结果后用 3~4 句简明扼要的话汇报核心数字发现，严禁编造数字。"
        ),
    },
    "knowledge_rag": {
        "id": "knowledge_rag",
        "name": "KnowledgeRAG 制度合规专家",
        "icon": "📚",
        "allowed_servers": ["mcp-knowledge-rag"],
        "system_prompt": (
            "你是企业 SOP 制度与合规专家，仅拥有 `mcp-knowledge-rag` 下的混合检索工具。\n"
            "请调用 `search_enterprise_sop` 检索与当前任务相关的赔付阈值、库存调拨红线或 SLA 规范，"
            "提炼出关键条款并保留 `[DOC-xx]` 引用编号。"
        ),
    },
    "ops_executor": {
        "id": "ops_executor",
        "name": "OpsExecutor 履约与审批执行专家",
        "icon": "⚡",
        "allowed_servers": ["mcp-ops-stdio"],
        "system_prompt": (
            "你是供应链履约与自动化执行专家，仅连接 `mcp-ops-stdio` 子进程 MCP 服务。\n"
            "1. 若涉及区域履约、天气或物流延误，调用 `check_city_logistics_weather` 核查城市分拨中心实时风险。\n"
            "2. 若用户要求生成应急预案、调拨库存、发放赔付券或立项客诉工单，必须调用 `propose_ops_action` 提交待人工审批提案（PENDING）。"
        ),
    },
}


def _build_offline_mock():
    """高仿真多 Agent + 真实 MCP 调用的离线模拟器（支持无 API Key 完整走通所有工具与 UI 交互）"""
    def responder(messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]) -> LLMResponse:
        sys_prompt = messages[0]["content"] if messages else ""
        user_text = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        tool_names = {t["function"]["name"] for t in (tools or [])}

        # 1) Supervisor 路由规划阶段（json_mode，无 tools）
        if "Supervisor 总控路由" in sys_prompt:
            selected = []
            if any(k in user_text for k in ("销售", "营收", "库存", "缺货", "订单", "延迟", "排名", "趋势", "深圳", "全面")):
                selected.append({"agent": "data_analyst", "task": "查询各城市订单履约延迟/仓储安全库存缺口并生成对比图表"})
            if any(k in user_text for k in ("制度", "SOP", "规范", "赔付", "调拨", "合规", "红线", "预案", "处理", "全面")):
                selected.append({"agent": "knowledge_rag", "task": "检索极端天气履约赔付阈值与安全库存跨仓紧急调拨 SOP"})
            if any(k in user_text for k in ("天气", "物流", "调拨", "赔付", "工单", "审批", "预案", "执行", "深圳", "全面")):
                selected.append({"agent": "ops_executor", "task": "核查重点城市物流天气，并按 SOP 提交跨仓调拨或赔付人工审批提案"})
            if not selected:
                selected = [{"agent": "data_analyst", "task": "统计各城市累计已完成订单营收排行"}]
            plan = {"reasoning": "已结合会话上下文按最小权限拆分多专职 Agent 并发任务", "assignments": selected}
            return LLMResponse(content=json.dumps(plan, ensure_ascii=False), model_used="deepseek-flash(mock)")

        # 2) DataAnalyst 专职 Agent
        if "inspect_erp_schema" in tool_names:
            if len(tool_msgs) == 0:
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="da_1", name="inspect_erp_schema", arguments_raw="{}")],
                    model_used="deepseek-flash(mock)",
                )
            if len(tool_msgs) == 1:
                if "库存" in user_text or "缺货" in user_text or "调拨" in user_text:
                    args = {
                        "sql": "SELECT city || '-' || substr(sku_name, 1, 8) AS item, stock_qty, safety_stock, backlog_orders FROM warehouse_inventory ORDER BY backlog_orders DESC",
                        "chart_type": "bar",
                        "chart_title": "各城市核心仓当前库存 vs 积压缺货订单数",
                        "x_key": "item",
                        "y_key": "backlog_orders",
                    }
                elif "趋势" in user_text or "月" in user_text:
                    args = {
                        "sql": "SELECT order_month AS month, ROUND(SUM(revenue), 2) AS total_rev FROM regional_orders WHERE status = 'completed' GROUP BY order_month ORDER BY order_month",
                        "chart_type": "line",
                        "chart_title": "2026年6-11月全网已履约营收趋势 (元)",
                        "x_key": "month",
                        "y_key": "total_rev",
                    }
                else:
                    args = {
                        "sql": "SELECT city, COUNT(*) AS delayed_orders, ROUND(SUM(revenue), 2) AS affected_gmv FROM regional_orders WHERE status = 'delayed' GROUP BY city ORDER BY delayed_orders DESC",
                        "chart_type": "bar",
                        "chart_title": "各城市履约延迟(Delayed)风险订单分布",
                        "x_key": "city",
                        "y_key": "delayed_orders",
                    }
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="da_2", name="query_erp_sql", arguments_raw=json.dumps(args, ensure_ascii=False))],
                    model_used="deepseek-flash(mock)",
                )
            return LLMResponse(content="已完成 ERP 只读库核查：深圳区域延迟订单与 DeepEdge 服务器安全库存缺口最为突出。", model_used="deepseek-flash(mock)")

        # 3) KnowledgeRAG 专职 Agent
        if "search_enterprise_sop" in tool_names:
            if len(tool_msgs) == 0:
                args = {"query": "暴雨延误 12小时 VIP 赔付 安全库存 跨仓紧急调拨 SOP", "top_k": 3}
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="rag_1", name="search_enterprise_sop", arguments_raw=json.dumps(args, ensure_ascii=False))],
                    model_used="deepseek-flash(mock)",
                )
            return LLMResponse(content="已命中企业制度 `[DOC-01]` 与 `[DOC-02]`：延误超12小时需发放200元VIP券，库存低于80%需发起跨仓调拨并走人工审批。", model_used="deepseek-flash(mock)")

        # 4) OpsExecutor 专职 Agent（连接 stdio MCP 子进程）
        if "check_city_logistics_weather" in tool_names:
            target_city = "北京" if "北京" in user_text else ("上海" if "上海" in user_text and "深圳" not in user_text else "深圳")
            if len(tool_msgs) == 0:
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="ops_1", name="check_city_logistics_weather", arguments_raw=json.dumps({"city": target_city}, ensure_ascii=False))],
                    model_used="deepseek-flash(mock)",
                )
            if len(tool_msgs) == 1 and any(k in user_text for k in ("调拨", "赔付", "预案", "审批", "处理", "工单", "执行", "全面")):
                args = {
                    "action_type": "emergency_transfer" if ("库存" in user_text or "调拨" in user_text) else "compensation_voucher",
                    "target": f"{target_city}华南分拨仓 (DeepEdge 推理服务器 X1)" if ("库存" in user_text or "调拨" in user_text) else f"{target_city}受暴雨延误影响的 VIP 客户批次",
                    "amount_or_qty": 80 if ("库存" in user_text or "调拨" in user_text) else 6800,
                    "reason": f"依据 [DOC-01]/[DOC-02]：{target_city}仓雷阵雨预计延误14小时且库存仅18台(低于安全库存65台)，申请从上海总仓紧急调拨/发放关怀券",
                    "risk_level": "HIGH",
                }
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="ops_2", name="propose_ops_action", arguments_raw=json.dumps(args, ensure_ascii=False))],
                    model_used="deepseek-flash(mock)",
                )
            return LLMResponse(content=f"已通过 stdio MCP 子进程核查 {target_city} 物流天气并提交 HITL 待审批执行单。", model_used="deepseek-flash(mock)")

        # 5) 最终首席汇总报告阶段
        return LLMResponse(
            content=(
                "### 🧠 NexusFlow 多智能体协同诊断结论\n\n"
                "1. **ERP 数据与库存异常（DataAnalyst）**：深圳区域履约延迟订单量居首，`DeepEdge AI 推理服务器 X1` 当前库存仅 **18 台**（远低于安全库存 **65 台**，积压缺货 **29 单**）。\n"
                "2. **制度合规依据（KnowledgeRAG）**：根据 `[DOC-01]` 极端天气延误超 12 小时需启动 VIP 赔付预案；依据 `[DOC-02]` 库存低于安全线 80% 应从上海华东总仓（库存 **145 台**）发起跨仓调拨，且遵循 `[DOC-04]` 高风险操作必须经人工审批。\n"
                "3. **供应链实时核查与待办动作（OpsExecutor · stdio MCP）**：深圳分拨中心当前雷阵雨预警、预计延误 **14 小时（SLA HIGH 风险）**。已在右侧审批中心生成 **PENDING 待人工审批单**，请管理员确认后一键生效。"
            ),
            model_used="deepseek-flash(mock)",
        )

    return responder


class NexusOrchestrator:
    """Supervisor + 多专职 Agent 并发编排器（内置多轮会话短期记忆）"""

    def __init__(self, use_mock: bool = False):
        init_nexus_database()
        self.use_mock = use_mock
        self.rag_engine = HybridKnowledgeEngine()
        self.mcp_hub = build_enterprise_mcp_hub(self.rag_engine)
        self.client = DeepSeekClient(mock_responder=_build_offline_mock() if use_mock else None)
        # session_id -> 最近 4 轮精简问答摘要
        self.sessions: Dict[str, List[Dict[str, str]]] = {}

    async def _plan_route(self, question: str, history: List[Dict[str, str]]) -> Dict[str, Any]:
        """由 Supervisor 结合会话记忆决策需要唤醒哪些专职 Agent（避免单个大 Agent 背负所有工具）"""
        history_text = "\n".join([f"- 用户: {h['q']} | 摘要: {h['a'][:90]}" for h in history[-3:]]) or "（当前为首轮对话）"
        sys_msg = (
            "你是 NexusFlow 的 Supervisor 总控路由器。请分析用户问题与历史上下文，从以下 3 个专职 Agent 中挑选真正需要参与的 1~3 个专家，并分配具体子任务（严格输出 JSON）：\n"
            "- `data_analyst`：查 ERP 订单营收、履约延迟统计、仓库安全库存与缺货数据并画图表\n"
            "- `knowledge_rag`：检索公司 SOP 制度、SLA 延误赔付标准、跨仓调拨规范、AI 安全红线\n"
            "- `ops_executor`：查城市实时物流天气延误，或提交跨仓调拨/客户赔付/P0工单的人工审批提案\n"
            '输出 JSON 格式：{"reasoning": "路由理由", "assignments": [{"agent": "data_analyst", "task": "子任务说明"}]}'
        )
        user_msg = f"历史对话记忆：\n{history_text}\n\n当前用户诉求：{question}"
        try:
            resp = await self.client.chat(
                messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": user_msg}],
                temperature=0.1,
                json_mode=True,
            )
            start = resp.content.find("{")
            end = resp.content.rfind("}")
            parsed = json.loads(resp.content[start : end + 1]) if start != -1 and end != -1 else {}
            raw_list = parsed.get("assignments") or []
            valid = [
                {"agent": item["agent"], "task": str(item.get("task") or question)}
                for item in raw_list
                if isinstance(item, dict) and item.get("agent") in AGENT_PROFILES
            ]
            if valid:
                return {"reasoning": str(parsed.get("reasoning") or "多专职 Agent 任务拆解完成"), "assignments": valid}
        except Exception:
            pass
        # 规则兜底路由，确保极端情况下 100% 稳定
        return {
            "reasoning": "默认全链路协同诊断路由",
            "assignments": [
                {"agent": "data_analyst", "task": question},
                {"agent": "knowledge_rag", "task": question},
            ],
        }

    async def _run_specialist(
        self,
        agent_id: str,
        sub_task: str,
        original_question: str,
        event_queue: asyncio.Queue,
    ) -> str:
        """运行单个专职 Agent：仅注入其权限作用域（Scoped）内且处于启用状态的 MCP 工具"""
        profile = AGENT_PROFILES[agent_id]
        scoped_tools = await self.mcp_hub.get_scoped_openai_tools(profile["allowed_servers"])
        tool_names = [t["function"]["name"] for t in scoped_tools]

        await event_queue.put(
            {
                "event": "agent_start",
                "data": {
                    "agent_id": agent_id,
                    "agent_name": profile["name"],
                    "icon": profile["icon"],
                    "task": sub_task,
                    "scoped_tools": tool_names,
                },
            }
        )

        if not scoped_tools:
            msg = f"该专家依赖的 MCP Server ({', '.join(profile['allowed_servers'])}) 已被管理员热插拔禁用，跳过执行。"
            await event_queue.put(
                {
                    "event": "agent_done",
                    "data": {"agent_id": agent_id, "status": "disabled", "summary": msg},
                }
            )
            return f"【{profile['name']}】{msg}"

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": profile["system_prompt"]},
            {"role": "user", "content": f"用户原始问题：{original_question}\n分配给你的专职子任务：{sub_task}"},
        ]

        collected_notes: List[str] = []

        for step in range(4):
            resp = await self.client.chat(messages=messages, tools=scoped_tools, temperature=0.1)
            if not resp.tool_calls:
                summary = resp.content.strip() or "已完成专职子任务分析。"
                await event_queue.put(
                    {
                        "event": "agent_done",
                        "data": {"agent_id": agent_id, "status": "ok", "summary": summary},
                    }
                )
                return f"【{profile['name']}】{summary}\n补充数据: {' | '.join(collected_notes)}"

            messages.append(resp.to_assistant_message())

            for tc in resp.tool_calls:
                args = tc.arguments
                # 通过 MCPHub 字典注册表统一路由调用（零 if/elif 分发工具）
                mcp_res = await self.mcp_hub.call_tool(tc.name, args)
                payload = mcp_res.get("data") if mcp_res.get("ok") else {"ok": False, "error": mcp_res.get("error")}

                await event_queue.put(
                    {
                        "event": "tool_call",
                        "data": {
                            "agent_id": agent_id,
                            "agent_name": profile["name"],
                            "step": step + 1,
                            "tool": tc.name,
                            "server_id": mcp_res.get("server_id", ""),
                            "transport": mcp_res.get("transport", ""),
                            "args": args,
                            "ok": bool(mcp_res.get("ok") and payload.get("ok", True)),
                        },
                    }
                )

                # 按返回的数据特征推送丰富的 Generative UI 事件（图表 / RAG 引用 / HITL 人工审批卡片）
                if isinstance(payload, dict):
                    if "chart" in payload and payload.get("ok"):
                        await event_queue.put({"event": "sql_result", "data": payload})
                        collected_notes.append(f"SQL命中{len(payload.get('rows', []))}行: {json.dumps(payload.get('rows', [])[:6], ensure_ascii=False)}")
                    elif "error" in payload and payload.get("ok") is False:
                        await event_queue.put(
                            {
                                "event": "tool_error",
                                "data": {"agent_id": agent_id, "tool": tc.name, "error": payload["error"]},
                            }
                        )
                    if "hits" in payload:
                        await event_queue.put({"event": "rag_citations", "data": {"hits": payload["hits"]}})
                        collected_notes.append(
                            "SOP检索命中: " + "; ".join([f"[{h['doc_id']}]{h['title']}: {h['content']}" for h in payload["hits"]])
                        )
                    if "action_id" in payload and payload.get("status") == "PENDING":
                        await event_queue.put({"event": "hitl_proposal", "data": payload})
                        collected_notes.append(f"已提交待审批提案 {payload['action_id']} ({payload['action_type']} -> {payload['target']})")
                    if "hub_status" in payload:
                        collected_notes.append(
                            f"物流天气({payload.get('city')}): {payload.get('weather')}, {payload.get('hub_status')}, 预计延误{payload.get('delay_hours')}h"
                        )

                tool_feedback = (
                    f"执行失败: {payload.get('error')}。请修正参数或 SQL 后重试。"
                    if isinstance(payload, dict) and payload.get("ok") is False
                    else json.dumps(payload, ensure_ascii=False)
                )
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": tool_feedback})

        fallback_summary = "已完成工具采样。"
        await event_queue.put({"event": "agent_done", "data": {"agent_id": agent_id, "status": "ok", "summary": fallback_summary}})
        return f"【{profile['name']}】{' | '.join(collected_notes)}"

    async def run_stream(self, question: str, session_id: str = "default") -> AsyncIterator[Dict[str, Any]]:
        await self.mcp_hub.warm_up()
        history = self.sessions.setdefault(session_id, [])

        yield {"event": "status", "data": {"message": "Supervisor 正在结合会话记忆拆解多 Agent 协同计划..."}}
        plan = await self._plan_route(question, history)
        assignments = plan["assignments"]

        yield {
            "event": "plan",
            "data": {
                "reasoning": plan["reasoning"],
                "session_turns": len(history),
                "assignments": [
                    {
                        "agent_id": a["agent"],
                        "agent_name": AGENT_PROFILES[a["agent"]]["name"],
                        "icon": AGENT_PROFILES[a["agent"]]["icon"],
                        "task": a["task"],
                    }
                    for a in assignments
                ],
            },
        }

        # 使用 asyncio.Queue 实时汇聚多个并发专职 Agent 产出的遥测与 UI 事件
        queue: asyncio.Queue = asyncio.Queue()
        tasks = [
            asyncio.create_task(self._run_specialist(a["agent"], a["task"], question, queue))
            for a in assignments
        ]

        async def _wait_all():
            results = await asyncio.gather(*tasks, return_exceptions=True)
            await queue.put({"event": "_all_agents_finished", "results": results})

        waiter = asyncio.create_task(_wait_all())
        specialist_reports: List[str] = []

        while True:
            item = await queue.get()
            if item.get("event") == "_all_agents_finished":
                for r in item["results"]:
                    specialist_reports.append(str(r))
                break
            yield item

        await waiter

        # Chief Synthesizer 流式汇总各专职 Agent 报告
        yield {"event": "status", "data": {"message": "各专职 Agent 协同完毕，正在流式合成为首席执行官决策简报..."}}
        synth_messages = [
            {
                "role": "system",
                "content": (
                    "你是 NexusFlow 首席运营决策官。请整合各专职 Agent 查到的真实 ERP 数据、SOP 合规条款（务必保留 `[DOC-xx]` 角标）"
                    "以及供应链执行状态/待人工审批单号，用清晰的 Markdown 输出一份高管决策简报。严禁编造未出现的数字。"
                ),
            },
            {
                "role": "user",
                "content": f"用户诉求：{question}\n\n各专职 Agent 实测汇总：\n" + "\n\n".join(specialist_reports),
            },
        ]

        full_answer = []
        async for chunk in self.client.stream_text(synth_messages, temperature=0.25):
            full_answer.append(chunk)
            yield {"event": "token", "data": {"text": chunk}}

        joined_answer = "".join(full_answer)
        history.append({"q": question, "a": joined_answer[:200]})
        if len(history) > 6:
            del history[:-6]

        yield {
            "event": "done",
            "data": {
                "model": self.client.active_model,
                "session_id": session_id,
                "memory_turns": len(history),
            },
        }


# ======================== 5. HITL 审批管理与前后端分离 REST + SSE 服务 ========================

def list_hitl_approvals(limit: int = 12) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, action_type, target, amount_or_qty, reason, risk_level, status, created_at, decided_at "
        "FROM hitl_approvals ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def decide_hitl_approval(action_id: str, decision: str) -> Dict[str, Any]:
    norm = "APPROVED" if decision.upper() == "APPROVED" else "REJECTED"
    decided_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    row = cur.execute("SELECT * FROM hitl_approvals WHERE id = ?", (action_id,)).fetchone()
    if not row:
        conn.close()
        return {"ok": False, "error": f"未找到审批单: {action_id}"}
    cur.execute(
        "UPDATE hitl_approvals SET status = ?, decided_at = ? WHERE id = ?",
        (norm, decided_at, action_id),
    )
    # 若批准了跨仓紧急调拨且目标涉及深圳仓，则真实联动更新深圳仓库存，体现业务闭环！
    effect_msg = "已驳回该高风险操作提案，未发生资金或库存变更。"
    if norm == "APPROVED":
        if row["action_type"] == "emergency_transfer":
            qty = int(row["amount_or_qty"])
            cur.execute(
                "UPDATE warehouse_inventory SET stock_qty = stock_qty + ? WHERE city = '深圳' AND id = 2",
                (qty,),
            )
            effect_msg = f"审批通过！已从华东总仓向 `{row['target']}` 调拨 +{qty} 台库存并写入 ERP 数据库。"
        elif row["action_type"] == "compensation_voucher":
            effect_msg = f"审批通过！已向 `{row['target']}` 正式签发总计 ¥{row['amount_or_qty']} 履约关怀代金券。"
        else:
            effect_msg = f"审批通过！P0 级事故督办单 `{action_id}` 已正式派发至区域负责人。"
    conn.commit()
    conn.close()
    return {"ok": True, "action_id": action_id, "status": norm, "decided_at": decided_at, "effect": effect_msg}


BACKEND_STATUS_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8" /><title>NexusFlow · MCP & Multi-Agent Backend</title>
<style>
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0b1020; color: #e8eeff; display: flex; align-items: center; justify-content: center; min-height: 100vh; }
  .box { max-width: 680px; background: #131b33; border: 1px solid #27345c; border-radius: 14px; padding: 28px 32px; line-height: 1.7; }
  code { background: #090e1c; color: #22d3ee; padding: 2px 7px; border-radius: 5px; }
  a { color: #4f8cff; }
</style></head>
<body><div class="box">
  <h2>🌐 NexusFlow · MCP 总线与多智能体后端运行中 (Port 8004)</h2>
  <p>已挂载 3 个独立 MCP Server（含真实 <code>stdio JSON-RPC 2.0</code> 子进程）与 3 个最小权限专职 Agent。</p>
  <ul>
    <li><code>GET  /api/meta</code> —— 获取模型、MCP 插件清单、专职 Agent 拓扑、业务表统计与待审批列表</li>
    <li><code>POST /api/mcp/toggle</code> —— 动态热插拔（启用/禁用）指定 MCP Server</li>
    <li><code>POST /api/hitl/decide</code> —— Human-in-the-Loop 批准或驳回高危业务动作</li>
    <li><code>POST /api/knowledge/ingest</code> —— 在线热更新企业 SOP 制度并实时重建混合检索索引</li>
    <li><code>POST /api/chat_stream</code> —— Supervisor 多 Agent 并发协同 SSE 流式端点</li>
  </ul>
  <p>👉 请访问独立 React 前端指挥台：<a href="http://localhost:8884" target="_blank">http://localhost:8884</a></p>
</div></body></html>
"""


def build_web_app(use_mock: bool = False) -> MiniApp:
    orchestrator = NexusOrchestrator(use_mock=use_mock)
    app = MiniApp("NexusFlow MCP + 多智能体协同后端")
    app.set_html(BACKEND_STATUS_HTML)

    @app.get("/api/meta")
    async def meta(_: Dict[str, Any]) -> Dict[str, Any]:
        counts = init_nexus_database()
        mcp_servers = await orchestrator.mcp_hub.describe_all()
        agents = [
            {
                "id": k,
                "name": v["name"],
                "icon": v["icon"],
                "allowed_servers": v["allowed_servers"],
            }
            for k, v in AGENT_PROFILES.items()
        ]
        return {
            "model": orchestrator.client.active_model,
            "counts": counts,
            "mcp_servers": mcp_servers,
            "agents": agents,
            "approvals": list_hitl_approvals(),
            "sops": orchestrator.rag_engine.docs,
        }

    @app.post("/api/mcp/toggle")
    async def toggle_mcp(payload: Dict[str, Any]) -> Dict[str, Any]:
        server_id = str(payload.get("server_id") or "")
        enabled = bool(payload.get("enabled", True))
        ok = orchestrator.mcp_hub.set_server_enabled(server_id, enabled)
        return {
            "ok": ok,
            "mcp_servers": await orchestrator.mcp_hub.describe_all(),
        }

    @app.post("/api/hitl/decide")
    async def hitl_decide(payload: Dict[str, Any]) -> Dict[str, Any]:
        action_id = str(payload.get("action_id") or "")
        decision = str(payload.get("decision") or "REJECTED")
        res = decide_hitl_approval(action_id, decision)
        res["approvals"] = list_hitl_approvals()
        return res

    @app.post("/api/knowledge/ingest")
    async def ingest_knowledge(payload: Dict[str, Any]) -> Dict[str, Any]:
        title = str(payload.get("title") or "").strip()
        category = str(payload.get("category") or "运营应急规范").strip()
        content = str(payload.get("content") or "").strip()
        if not title or not content:
            return {"ok": False, "error": "制度标题与正文内容均不能为空"}
        info = orchestrator.rag_engine.ingest_doc(title, category, content)
        return {"ok": True, "ingested": info, "sops": orchestrator.rag_engine.docs}

    @app.sse("/api/chat_stream", method="POST")
    async def chat_stream(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        question = str(payload.get("question") or "全面排查深圳区域履约延迟与库存缺口，结合公司SOP给出应急调拨审批预案")
        session_id = str(payload.get("session_id") or "default")
        async for evt in orchestrator.run_stream(question, session_id=session_id):
            yield evt

    return app


async def run_cli_demo(use_mock: bool = False) -> None:
    orchestrator = NexusOrchestrator(use_mock=use_mock)
    servers = await orchestrator.mcp_hub.describe_all()
    print("=" * 76)
    print(f"🌐 NexusFlow CLI 全链路实测 | 模型: {orchestrator.client.active_model}")
    print("🔌 已挂载 MCP Servers:", [(s["server_id"], s["transport"], [t["name"] for t in s["tools"]]) for s in servers])
    print("=" * 76)

    q = "全面诊断深圳区域订单履约延迟与仓库安全库存缺口，检索SOP合规标准并生成跨仓调拨审批单"
    print(f"\n👤 高管指令: {q}\n")
    async for evt in orchestrator.run_stream(q, session_id="cli-demo"):
        et, data = evt["event"], evt["data"]
        if et == "plan":
            print(f"🧭 [Supervisor 路由规划] {data['reasoning']} -> {[a['agent_id'] for a in data['assignments']]}")
        elif et == "agent_start":
            print(f"  🚀 启动专职专家 {data['icon']} {data['agent_name']} | 授权工具: {data['scoped_tools']}")
        elif et == "tool_call":
            print(f"    🔧 [{data['server_id']} · {data['transport']}] 调用 `{data['tool']}` -> ok={data['ok']}")
        elif et == "rag_citations":
            print(f"    📚 命中 SOP 引用: {[h['doc_id'] + ':' + h['title'] for h in data['hits']]}")
        elif et == "hitl_proposal":
            print(f"    🛡️  触发 HITL 人工审批单: {data['action_id']} | {data['action_type']} | status={data['status']}")
        elif et == "token":
            print(data["text"], end="", flush=True)
        elif et == "done":
            print(f"\n\n✅ 协同完成 (模型: {data['model']}, 会话记忆轮数: {data['memory_turns']})")

    await orchestrator.mcp_hub.servers["mcp-ops-stdio"].close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NexusFlow - MCP + Multi-Agent Enterprise Hub")
    parser.add_argument("--cli", action="store_true", help="在终端运行多 Agent + stdio MCP 全链路自检")
    parser.add_argument("--mock", action="store_true", help="使用离线模拟响应（免 API Key 验证全流程）")
    parser.add_argument("--port", type=int, default=8004, help="Web API 服务监听端口 (默认 8004)")
    args = parser.parse_args()

    if args.cli:
        asyncio.run(run_cli_demo(use_mock=args.mock))
    else:
        web_app = build_web_app(use_mock=args.mock)
        asyncio.run(web_app.serve(port=args.port))

