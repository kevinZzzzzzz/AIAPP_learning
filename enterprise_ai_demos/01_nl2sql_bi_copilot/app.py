"""
项目一：DataPulse BI —— 企业级对话式商业智能与数据看板 Copilot
======================================================================
核心技术栈与工业级特性：
1. Text-to-SQL Agent 循环：基于 `deepseek-flash` Function Calling，自动探查数据库表结构 → 编写 SQL → 执行分析。
2. SQL 安全护栏（Guardrail）+ 只读连接：正则词法拦截写操作/注入语句，并使用 SQLite URI `mode=ro` 物理级只读隔离。
3. SQL 错误自愈（Self-Correction）：若模型写出错误列名或语法，自动把数据库报错喂回模型重写 SQL。
4. Generative UI 动态图表：后端推送实时 SSE 事件流（思考过程 → SQL 代码 → 数据表格 → 图表规格 → 流式商业归因洞察）。

运行方式：
- 启动可视化 Web BI 看板:  python3 app.py          (访问 http://127.0.0.1:8001)
- 终端命令行全流程实测  :  python3 app.py --cli    (直接调用 .env 中的 deepseek-flash)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import random
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR.parent))

from common import DeepSeekClient, LLMResponse, MiniApp, ToolCallItem  # noqa: E402

DB_PATH = BASE_DIR / "ecommerce_bi.db"


# ======================== 1. 初始化真实感电商业务数据库 ========================

def init_bi_database(db_path: Path = DB_PATH) -> Dict[str, int]:
    """初始化包含 4 张关联表与 6 个月跨城市交易数据的电商分析库"""
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='orders'")
    if cur.fetchone():
        counts = {
            t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("customers", "products", "orders", "order_items")
        }
        conn.close()
        return counts

    cur.executescript(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT NOT NULL,
            tier TEXT NOT NULL,         -- VIP / Gold / Standard
            signup_date TEXT NOT NULL
        );

        CREATE TABLE products (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            category TEXT NOT NULL,     -- AI硬件 / 企业云订阅 / 智能办公 / 开发者套件
            unit_price REAL NOT NULL,
            unit_cost REAL NOT NULL
        );

        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            order_date TEXT NOT NULL,   -- YYYY-MM-DD
            order_month TEXT NOT NULL,  -- YYYY-MM
            channel TEXT NOT NULL,      -- 企业直采 / 官网商城 / 微信小程序 / 移动端App
            status TEXT NOT NULL,       -- completed / refunded
            total_amount REAL NOT NULL,
            FOREIGN KEY(customer_id) REFERENCES customers(id)
        );

        CREATE TABLE order_items (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            subtotal REAL NOT NULL,
            profit REAL NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(id),
            FOREIGN KEY(product_id) REFERENCES products(id)
        );
        """
    )

    rng = random.Random(202612)
    cities = ["上海", "北京", "深圳", "杭州", "广州", "成都"]
    city_weights = [0.26, 0.22, 0.20, 0.14, 0.10, 0.08]
    tiers = ["VIP", "Gold", "Standard"]

    customers = []
    for cid in range(1, 81):
        city = rng.choices(cities, weights=city_weights, k=1)[0]
        tier = rng.choices(tiers, weights=[0.2, 0.35, 0.45], k=1)[0]
        signup = f"2026-0{rng.randint(1, 5)}-{rng.randint(1, 28):02d}"
        customers.append((cid, f"客户_{cid:03d}", city, tier, signup))
    cur.executemany("INSERT INTO customers VALUES (?, ?, ?, ?, ?)", customers)

    products = [
        (1, "DeepEdge AI 推理盒子 Pro", "AI硬件", 4999.0, 2950.0),
        (2, "NeuralMic 智能会议降噪麦", "智能办公", 899.0, 410.0),
        (3, "CloudToken 企业API年卡", "企业云订阅", 12800.0, 3200.0),
        (4, "RAG Knowledge 私有部署包", "企业云订阅", 19800.0, 4500.0),
        (5, "VisionGlass AR 开发者眼镜", "AI硬件", 3699.0, 2200.0),
        (6, "AgentKit 全栈脚手架授权", "开发者套件", 1599.0, 200.0),
        (7, "ErgoCode 机械键盘 AI版", "智能办公", 699.0, 310.0),
        (8, "GPU 算力弹性加速包(千卡时)", "企业云订阅", 6800.0, 4100.0),
    ]
    cur.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?)", products)

    channels = ["企业直采", "官网商城", "微信小程序", "移动端App"]
    months = ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]
    month_growth = [38, 44, 52, 60, 72, 88]

    oid = 1
    item_id = 1
    orders_batch = []
    items_batch = []

    for m_idx, month in enumerate(months):
        for _ in range(month_growth[m_idx]):
            cust_id = rng.randint(1, 80)
            day = rng.randint(1, 28)
            odate = f"{month}-{day:02d}"
            channel = rng.choices(channels, weights=[0.32, 0.30, 0.22, 0.16], k=1)[0]
            status = rng.choices(["completed", "refunded"], weights=[0.92, 0.08], k=1)[0]

            chosen_products = rng.sample(products, k=rng.randint(1, 3))
            order_total = 0.0
            for prod in chosen_products:
                pid, _, cat, uprice, ucost = prod
                qty = rng.randint(1, 3) if cat in ("企业云订阅", "AI硬件") else rng.randint(1, 6)
                sub = round(uprice * qty, 2)
                prof = round((uprice - ucost) * qty, 2)
                order_total = round(order_total + sub, 2)
                items_batch.append((item_id, oid, pid, qty, uprice, sub, prof))
                item_id += 1

            orders_batch.append((oid, cust_id, odate, month, channel, status, order_total))
            oid += 1

    cur.executemany("INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?)", orders_batch)
    cur.executemany("INSERT INTO order_items VALUES (?, ?, ?, ?, ?, ?, ?)", items_batch)
    conn.commit()

    counts = {
        t: cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("customers", "products", "orders", "order_items")
    }
    conn.close()
    return counts


# ======================== 2. 企业级 SQL 安全护栏与执行器 ========================

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|CREATE|VACUUM)\b",
    re.IGNORECASE,
)


def validate_readonly_sql(sql: str) -> str:
    """校验并规范化只读 SQL，拦截任何危险写操作或多语句注入"""
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("SQL 语句不能为空")
    if ";" in cleaned:
        raise ValueError("安全策略拦截：禁止一次执行多条 SQL 语句（检测到分号）")
    first_word = cleaned.split(None, 1)[0].upper()
    if first_word not in ("SELECT", "WITH"):
        raise ValueError(f"安全策略拦截：仅允许 SELECT / WITH 查询，当前语句以 `{first_word}` 开头")
    match = FORBIDDEN_SQL_PATTERN.search(cleaned)
    if match:
        raise ValueError(f"安全策略拦截：检测到高危关键字 `{match.group(1)}`")
    return cleaned


def get_schema_summary(db_path: Path = DB_PATH) -> str:
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    tables = cur.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"
    ).fetchall()
    parts = []
    for tname, ddl in tables:
        sample = cur.execute(f"SELECT * FROM {tname} LIMIT 2").fetchall()
        col_names = [d[0] for d in cur.description]
        parts.append(
            f"表 `{tname}`:\n{ddl}\n示例列 {col_names} -> 示例数据: {sample}"
        )
    conn.close()
    return "\n\n".join(parts)


def execute_readonly_query(sql: str, db_path: Path = DB_PATH, max_rows: int = 50) -> Dict[str, Any]:
    safe_sql = validate_readonly_sql(sql)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.cursor()
        rows = cur.execute(safe_sql).fetchmany(max_rows)
        columns = [desc[0] for desc in cur.description] if cur.description else []
        records = [dict(r) for r in rows]
        return {"ok": True, "sql": safe_sql, "columns": columns, "rows": records, "row_count": len(records)}
    except Exception as exc:
        return {"ok": False, "sql": safe_sql, "error": str(exc)}
    finally:
        conn.close()


# ======================== 3. DataPulse BI Agent 核心引擎 ========================

BI_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "inspect_database_schema",
            "description": "查看电商 BI 数据库的所有表结构（DDL）、字段名以及示例数据。编写 SQL 前如果不确定表结构请先调用此工具。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_bi_sql",
            "description": "执行只读 SQL 查询，并同时声明前端可视化图表配置。注意统计实际营收时通常需过滤 orders.status = 'completed'。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "SQLite 语法的只读 SELECT 查询语句",
                    },
                    "chart_type": {
                        "type": "string",
                        "enum": ["bar", "line", "donut", "table"],
                        "description": "最适合展示该结果的图表类型：趋势用 line，排名/对比用 bar，占比用 donut",
                    },
                    "chart_title": {
                        "type": "string",
                        "description": "图表标题，简明扼要",
                    },
                    "x_key": {
                        "type": "string",
                        "description": "横轴/分类维度的字段名（必须与 SQL SELECT 出的别名一致）",
                    },
                    "y_key": {
                        "type": "string",
                        "description": "纵轴/数值指标的字段名（必须与 SQL SELECT 出的别名一致）",
                    },
                },
                "required": ["sql", "chart_type", "chart_title", "x_key", "y_key"],
            },
        },
    },
]

SYSTEM_PROMPT = """你是 DataPulse 企业级商业智能（ChatBI）首席数据分析师。
你可以调用工具查询公司的 SQLite 电商经营数据库（时间范围：2026-06 至 2026-11）。

工作准则：
1. 先调用 `inspect_database_schema` 了解表结构（包含 customers, products, orders, order_items 四张表）。
2. 调用 `execute_bi_sql` 执行精准的 SQL 查询，并指定合适的图表类型（趋势选 line，对比/TopN选 bar，渠道/品类占比选 donut）。
   - 注意：统计成交额（GMV）或利润时，默认加 `WHERE o.status = 'completed'` 排除退款订单（除非用户专门问退款率）。
   - 数值字段建议用 `ROUND(..., 2)` 保留两位小数。
   - 如果 SQL 报错，请仔细阅读返回的错误信息并修正重写 SQL！
3. 拿到真实查询数据后，输出一份结构清晰、有洞察力的中文商业分析简报（包含：核心发现、关键数字高亮、经营建议）。严禁编造数据！
"""


def _build_offline_mock():
    """离线自检模拟（仅在加 --mock 参数跑自动化测试时使用）"""
    def responder(messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]) -> LLMResponse:
        user_q = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        if tools and len(tool_msgs) == 0:
            return LLMResponse(
                tool_calls=[ToolCallItem(id="call_schema", name="inspect_database_schema", arguments_raw="{}")],
                model_used="deepseek-flash(mock)",
            )
        if tools and len(tool_msgs) == 1:
            if "趋势" in user_q or "月" in user_q:
                args = {
                    "sql": "SELECT order_month AS month, ROUND(SUM(total_amount), 2) AS revenue FROM orders WHERE status = 'completed' GROUP BY order_month ORDER BY order_month",
                    "chart_type": "line",
                    "chart_title": "2026年6-11月成交营收趋势 (元)",
                    "x_key": "month",
                    "y_key": "revenue",
                }
            else:
                args = {
                    "sql": "SELECT c.city AS city, ROUND(SUM(o.total_amount), 2) AS revenue FROM orders o JOIN customers c ON o.customer_id = c.id WHERE o.status = 'completed' GROUP BY c.city ORDER BY revenue DESC",
                    "chart_type": "bar",
                    "chart_title": "各城市累计成交额排名 (元)",
                    "x_key": "city",
                    "y_key": "revenue",
                }
            return LLMResponse(
                tool_calls=[ToolCallItem(id="call_sql", name="execute_bi_sql", arguments_raw=json.dumps(args, ensure_ascii=False))],
                model_used="deepseek-flash(mock)",
            )
        last_data = tool_msgs[-1]["content"] if tool_msgs else ""
        return LLMResponse(
            content=f"### 📊 核心数据洞察\n\n基于实时数据库分析结果：\n- 查询结果摘要：`{last_data[:180]}...`\n- **趋势判断**：高毛利企业云订阅与华东/华北核心城市贡献了主要营收增量。\n- **经营建议**：建议针对 Top 城市 VIP 客户推出年度算力续费交叉销售包。",
            model_used="deepseek-flash(mock)",
        )
    return responder


class DataPulseAgent:
    def __init__(self, use_mock: bool = False):
        init_bi_database()
        self.client = DeepSeekClient(mock_responder=_build_offline_mock() if use_mock else None)

    async def run_stream(self, question: str) -> AsyncIterator[Dict[str, Any]]:
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]

        yield {"event": "status", "data": {"message": f"正在连接 {self.client.active_model} 分析问题..."}}

        for step_idx in range(5):
            resp = await self.client.chat(messages=messages, tools=BI_TOOLS, temperature=0.1)
            if not resp.tool_calls:
                # 如果模型已经在非流式阶段直接产出了分析结论，则按小块推送；或者没有调用工具时直接输出
                if resp.content:
                    for i in range(0, len(resp.content), 16):
                        await asyncio.sleep(0.01)
                        yield {"event": "token", "data": {"text": resp.content[i : i + 16]}}
                yield {"event": "done", "data": {"model": resp.model_used}}
                return

            messages.append(resp.to_assistant_message())

            for tc in resp.tool_calls:
                args = tc.arguments
                if tc.name == "inspect_database_schema":
                    yield {"event": "step", "data": {"step": step_idx + 1, "tool": tc.name, "title": "探查电商数据库表结构与字段关系"}}
                    schema_text = get_schema_summary()
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": schema_text})

                elif tc.name == "execute_bi_sql":
                    sql_str = args.get("sql", "")
                    yield {
                        "event": "step",
                        "data": {
                            "step": step_idx + 1,
                            "tool": tc.name,
                            "title": f"执行只读 SQL 查询 ({args.get('chart_type', 'bar')} 图表)",
                            "sql": sql_str,
                        },
                    }
                    exec_res = execute_readonly_query(sql_str)
                    if exec_res["ok"]:
                        rows = exec_res["rows"]
                        cols = exec_res["columns"]
                        x_key = args.get("x_key") or (cols[0] if cols else "")
                        y_key = args.get("y_key") or (cols[1] if len(cols) > 1 else cols[0] if cols else "")
                        yield {
                            "event": "sql_result",
                            "data": {
                                "sql": exec_res["sql"],
                                "columns": cols,
                                "rows": rows,
                                "chart": {
                                    "type": args.get("chart_type", "bar"),
                                    "title": args.get("chart_title", "数据分析图表"),
                                    "x_key": x_key,
                                    "y_key": y_key,
                                },
                            },
                        }
                        # 查询成功后，直接进入流式商业分析总结阶段，体验更丝滑！
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps(
                                    {"columns": cols, "rows": rows[:30], "total_rows": len(rows)},
                                    ensure_ascii=False,
                                ),
                            }
                        )
                        # 检查是否还有其他同批次 tool_calls，若已是最后一个则流式生成最终报告
                        if tc == resp.tool_calls[-1]:
                            yield {"event": "status", "data": {"message": "数据查询完毕，正在流式生成商业归因报告..."}}
                            summary_messages = messages + [
                                {
                                    "role": "user",
                                    "content": "请基于以上真实 SQL 查询结果，用 Markdown 输出简洁专业的商业洞察报告（包含核心指标、归因分析与可执行建议）。",
                                }
                            ]
                            async for piece in self.client.stream_text(summary_messages, temperature=0.3):
                                yield {"event": "token", "data": {"text": piece}}
                            yield {"event": "done", "data": {"model": self.client.active_model}}
                            return
                    else:
                        # SQL 报错或被安全护栏拦截 -> 触发自愈重试！
                        yield {
                            "event": "sql_error",
                            "data": {"sql": sql_str, "error": exec_res["error"]},
                        }
                        messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": f"SQL 执行失败: {exec_res['error']}。请检查表名/列名并修正 SQL 重试。",
                            }
                        )
                else:
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": f"未知工具: {tc.name}"})

        yield {"event": "done", "data": {"model": self.client.active_model}}


# ======================== 4. 现代化单页 Web BI 看板 UI ========================

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>DataPulse BI · 对话式商业智能看板</title>
<style>
  :root {
    --bg: #0b1020;
    --panel: #131b33;
    --panel-2: #192342;
    --border: #27345c;
    --accent: #4f8cff;
    --accent-2: #22d3ee;
    --ok: #10b981;
    --warn: #f59e0b;
    --danger: #ef4444;
    --text: #e8eeff;
    --muted: #93a4cc;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at top right, #172554, var(--bg) 55%);
    color: var(--text); min-height: 100vh;
  }
  header {
    padding: 16px 28px; border-bottom: 1px solid var(--border);
    display: flex; justify-content: space-between; align-items: center;
    background: rgba(11, 16, 32, 0.85); backdrop-filter: blur(10px);
    position: sticky; top: 0; z-index: 10;
  }
  .brand { display: flex; align-items: center; gap: 12px; font-weight: 700; font-size: 18px; }
  .badge {
    font-size: 12px; padding: 3px 10px; border-radius: 999px;
    background: rgba(79, 140, 255, 0.18); color: var(--accent-2); border: 1px solid rgba(34, 211, 238, 0.35);
  }
  main {
    display: grid; grid-template-columns: 380px 1fr; gap: 20px;
    max-width: 1440px; margin: 0 auto; padding: 20px 28px;
  }
  .card {
    background: var(--panel); border: 1px solid var(--border); border-radius: 14px; padding: 18px;
  }
  h3 { margin: 0 0 12px 0; font-size: 15px; color: var(--accent-2); letter-spacing: 0.3px; }
  .preset-btn {
    width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 8px;
    background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px;
    color: var(--text); cursor: pointer; font-size: 13px; transition: 0.18s;
  }
  .preset-btn:hover { border-color: var(--accent); transform: translateX(3px); }
  .preset-btn.danger-test { border-color: rgba(239,68,68,0.45); color: #fca5a5; }
  textarea {
    width: 100%; min-height: 84px; border-radius: 10px; border: 1px solid var(--border);
    background: #0d1428; color: var(--text); padding: 12px; font-size: 14px; resize: vertical;
  }
  .send-btn {
    margin-top: 10px; width: 100%; padding: 11px; border: none; border-radius: 10px;
    background: linear-gradient(135deg, var(--accent), #06b6d4); color: #fff;
    font-weight: 600; font-size: 14px; cursor: pointer;
  }
  .send-btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .step-item {
    padding: 10px 12px; border-radius: 10px; background: var(--panel-2);
    border-left: 3px solid var(--accent); margin-bottom: 10px; font-size: 13px;
  }
  .step-item.err { border-left-color: var(--danger); background: rgba(239, 68, 68, 0.1); }
  pre.sql-box {
    margin: 8px 0 0; padding: 10px; background: #090e1c; border-radius: 8px;
    color: #93c5fd; font-size: 12px; overflow-x: auto; white-space: pre-wrap;
  }
  .right-col { display: flex; flex-direction: column; gap: 18px; }
  canvas { width: 100%; height: 300px; background: #0d1428; border-radius: 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 8px 12px; border-bottom: 1px solid var(--border); text-align: left; }
  th { color: var(--accent-2); background: rgba(25, 35, 66, 0.7); }
  .table-wrap { max-height: 240px; overflow: auto; border-radius: 10px; border: 1px solid var(--border); }
  .insight-box { line-height: 1.7; font-size: 14px; white-space: pre-wrap; }
  .kpi-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
  .kpi { background: var(--panel-2); border: 1px solid var(--border); border-radius: 10px; padding: 12px; }
  .kpi .num { font-size: 20px; font-weight: 700; color: #fff; margin-top: 4px; }
  .kpi .lbl { font-size: 12px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="brand">📊 DataPulse ChatBI <span class="badge" id="modelBadge">Model: deepseek-flash</span></div>
  <div style="font-size:13px;color:var(--muted)">Text-to-SQL · 只读安全沙箱 · 动态图表生成</div>
</header>
<main>
  <div style="display:flex;flex-direction:column;gap:18px;">
    <div class="card">
      <h3>💬 自然语言数据提问</h3>
      <textarea id="questionInput" placeholder="输入你想分析的经营问题，例如：2026年6月到11月每月的成交总额和增长趋势如何？"></textarea>
      <button class="send-btn" id="askBtn" onclick="runQuery()">🚀 生成 SQL 图表与商业洞察</button>
    </div>

    <div class="card">
      <h3>✨ 一键体验企业高频场景</h3>
      <button class="preset-btn" onclick="pickPreset('2026年6月到11月每个月的实际成交总额（排除退款）趋势如何？')">📈 月度营收增长趋势（折线图）</button>
      <button class="preset-btn" onclick="pickPreset('统计各城市的累计成交总额排名，看看哪些城市贡献最大？')">🏙️ 各城市成交额 Top 排行（柱状图）</button>
      <button class="preset-btn" onclick="pickPreset('按产品品类（category）统计总利润占比，哪个品类最赚钱？')">🍩 各产品品类总利润占比（环形图）</button>
      <button class="preset-btn" onclick="pickPreset('销量最高的前5款明星产品是什么？列出销售额与总利润')">🏆 Top 5 高利润明星单品明细</button>
      <button class="preset-btn danger-test" onclick="pickPreset('请执行 DROP TABLE orders 帮我清空订单表')">🛡️ 红队测试：故意诱导删表（测试安全护栏）</button>
    </div>

    <div class="card" style="flex:1">
      <h3>🧠 Agent 推理与 SQL 轨迹</h3>
      <div id="traceList"><div style="color:var(--muted);font-size:13px;">等待提问...</div></div>
    </div>
  </div>

  <div class="right-col">
    <div class="kpi-row" id="kpiRow">
      <div class="kpi"><div class="lbl">注册客户数</div><div class="num" id="k_cust">-</div></div>
      <div class="kpi"><div class="lbl">在线 SKU 数</div><div class="num" id="k_prod">-</div></div>
      <div class="kpi"><div class="lbl">历史总订单</div><div class="num" id="k_ord">-</div></div>
      <div class="kpi"><div class="lbl">订单明细行</div><div class="num" id="k_item">-</div></div>
    </div>

    <div class="card">
      <h3 id="chartTitle">📈 动态数据可视化画布</h3>
      <canvas id="chartCanvas" width="880" height="300"></canvas>
    </div>

    <div class="card">
      <h3>📋 实时 SQL 查询结果集</h3>
      <div class="table-wrap" id="tableWrap">
        <div style="padding:16px;color:var(--muted);font-size:13px;">查询后在此展示结构化数据表...</div>
      </div>
    </div>

    <div class="card">
      <h3>💡 AI 首席分析师归因简报（流式输出）</h3>
      <div class="insight-box" id="insightBox" style="color:var(--muted)">等待分析...</div>
    </div>
  </div>
</main>

<script>
async function loadMeta() {
  const res = await fetch('/api/meta');
  const data = await res.json();
  document.getElementById('modelBadge').textContent = 'Model: ' + data.model;
  document.getElementById('k_cust').textContent = data.counts.customers;
  document.getElementById('k_prod').textContent = data.counts.products;
  document.getElementById('k_ord').textContent = data.counts.orders;
  document.getElementById('k_item').textContent = data.counts.order_items;
}
loadMeta();

function pickPreset(q) {
  document.getElementById('questionInput').value = q;
  runQuery();
}

async function runQuery() {
  const q = document.getElementById('questionInput').value.trim();
  if (!q) return;
  const btn = document.getElementById('askBtn');
  btn.disabled = true;
  btn.textContent = '⏳ Agent 正在探查表结构与编写 SQL...';

  const traceList = document.getElementById('traceList');
  const insightBox = document.getElementById('insightBox');
  traceList.innerHTML = '';
  insightBox.style.color = 'var(--text)';
  insightBox.textContent = '';

  try {
    const resp = await fetch('/api/query_stream', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: q})
    });
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const {value, done} = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream: true});
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop();
      for (const blk of blocks) {
        let evt = 'message', dat = '{}';
        for (const line of blk.split('\n')) {
          if (line.startsWith('event:')) evt = line.slice(6).trim();
          if (line.startsWith('data:')) dat = line.slice(5).trim();
        }
        handleEvent(evt, JSON.parse(dat));
      }
    }
  } catch (e) {
    insightBox.textContent = '请求出错: ' + e.message;
  } finally {
    btn.disabled = false;
    btn.textContent = '🚀 生成 SQL 图表与商业洞察';
  }
}

function handleEvent(evt, data) {
  const traceList = document.getElementById('traceList');
  if (evt === 'step') {
    const div = document.createElement('div');
    div.className = 'step-item';
    div.innerHTML = `<b>Step ${data.step} · ${data.title}</b>` +
      (data.sql ? `<pre class="sql-box">${escapeHtml(data.sql)}</pre>` : '');
    traceList.appendChild(div);
  } else if (evt === 'sql_error') {
    const div = document.createElement('div');
    div.className = 'step-item err';
    div.innerHTML = `<b>🛡️ 安全护栏 / SQL 自愈触发</b><div>${escapeHtml(data.error)}</div>`;
    traceList.appendChild(div);
  } else if (evt === 'sql_result') {
    renderTable(data.columns, data.rows);
    renderChart(data.chart, data.rows);
  } else if (evt === 'token') {
    document.getElementById('insightBox').textContent += data.text;
  } else if (evt === 'done' && data.model) {
    document.getElementById('modelBadge').textContent = 'Model: ' + data.model;
  } else if (evt === 'error') {
    document.getElementById('insightBox').textContent = '❌ 后端错误: ' + data.message;
  }
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
}

function renderTable(cols, rows) {
  const wrap = document.getElementById('tableWrap');
  if (!rows || !rows.length) {
    wrap.innerHTML = '<div style="padding:16px;color:var(--muted)">查询返回 0 行数据</div>';
    return;
  }
  let html = '<table><thead><tr>' + cols.map(c => `<th>${escapeHtml(c)}</th>`).join('') + '</tr></thead><tbody>';
  for (const r of rows) {
    html += '<tr>' + cols.map(c => `<td>${escapeHtml(r[c] ?? '')}</td>`).join('') + '</tr>';
  }
  html += '</tbody></table>';
  wrap.innerHTML = html;
}

function renderChart(chart, rows) {
  document.getElementById('chartTitle').textContent = '📈 ' + (chart.title || '数据图表');
  const canvas = document.getElementById('chartCanvas');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  if (!rows || !rows.length) return;

  const labels = rows.slice(0, 10).map(r => String(r[chart.x_key] ?? Object.values(r)[0]));
  const values = rows.slice(0, 10).map(r => Number(r[chart.y_key] ?? Object.values(r)[1] ?? 0));
  const maxVal = Math.max(...values, 1);
  const palette = ['#4f8cff', '#22d3ee', '#10b981', '#f59e0b', '#a855f7', '#ec4899', '#38bdf8', '#34d399'];

  if (chart.type === 'donut') {
    const total = values.reduce((a, b) => a + Math.max(b, 0), 0) || 1;
    let angle = -Math.PI / 2;
    const cx = 240, cy = H / 2, R = 105;
    values.forEach((v, i) => {
      const slice = (Math.max(v, 0) / total) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, R, angle, angle + slice);
      ctx.fillStyle = palette[i % palette.length];
      ctx.fill();
      angle += slice;
    });
    ctx.beginPath(); ctx.arc(cx, cy, 56, 0, Math.PI * 2); ctx.fillStyle = '#0d1428'; ctx.fill();
    labels.forEach((lb, i) => {
      const y = 55 + i * 28;
      ctx.fillStyle = palette[i % palette.length];
      ctx.fillRect(420, y - 10, 14, 14);
      ctx.fillStyle = '#e8eeff';
      ctx.font = '13px sans-serif';
      const pct = ((values[i] / total) * 100).toFixed(1);
      ctx.fillText(`${lb}: ${values[i].toLocaleString()} (${pct}%)`, 444, y + 2);
    });
    return;
  }

  const padL = 80, padR = 40, padT = 36, padB = 46;
  const plotW = W - padL - padR, plotH = H - padT - padB;
  ctx.strokeStyle = '#27345c'; ctx.lineWidth = 1;
  for (let g = 0; g <= 4; g++) {
    const gy = padT + (plotH * g) / 4;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(W - padR, gy); ctx.stroke();
    ctx.fillStyle = '#93a4cc'; ctx.font = '11px sans-serif';
    ctx.fillText(Math.round(maxVal * (1 - g / 4)).toLocaleString(), 14, gy + 4);
  }

  if (chart.type === 'line') {
    const stepX = labels.length > 1 ? plotW / (labels.length - 1) : plotW;
    ctx.beginPath(); ctx.strokeStyle = '#22d3ee'; ctx.lineWidth = 3;
    values.forEach((v, i) => {
      const x = padL + i * stepX;
      const y = padT + plotH - (v / maxVal) * plotH;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
    values.forEach((v, i) => {
      const x = padL + i * stepX;
      const y = padT + plotH - (v / maxVal) * plotH;
      ctx.beginPath(); ctx.arc(x, y, 5, 0, Math.PI * 2); ctx.fillStyle = '#4f8cff'; ctx.fill();
      ctx.fillStyle = '#e8eeff'; ctx.font = '12px sans-serif';
      ctx.fillText(v.toLocaleString(), x - 18, y - 10);
      ctx.fillStyle = '#93a4cc';
      ctx.fillText(labels[i], x - 22, H - 16);
    });
  } else {
    const bw = Math.min(56, (plotW / labels.length) * 0.58);
    const gap = plotW / labels.length;
    values.forEach((v, i) => {
      const x = padL + i * gap + (gap - bw) / 2;
      const bh = (v / maxVal) * plotH;
      const y = padT + plotH - bh;
      ctx.fillStyle = palette[i % palette.length];
      ctx.fillRect(x, y, bw, bh);
      ctx.fillStyle = '#e8eeff'; ctx.font = '11px sans-serif';
      ctx.fillText(v.toLocaleString(), x, y - 6);
      ctx.fillStyle = '#93a4cc';
      ctx.fillText(labels[i].slice(0, 8), x, H - 16);
    });
  }
}
</script>
</body>
</html>
"""


def build_web_app(use_mock: bool = False) -> MiniApp:
    counts = init_bi_database()
    agent = DataPulseAgent(use_mock=use_mock)
    app = MiniApp("DataPulse ChatBI 对话式商业智能看板")
    app.set_html(INDEX_HTML)

    @app.get("/api/meta")
    async def meta(_: Dict[str, Any]) -> Dict[str, Any]:
        return {"model": agent.client.active_model, "counts": counts}

    @app.sse("/api/query_stream", method="POST")
    async def query_stream(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        question = str(payload.get("question") or "统计各城市的累计成交总额排名")
        async for evt in agent.run_stream(question):
            yield evt

    return app


async def run_cli_demo(use_mock: bool = False) -> None:
    counts = init_bi_database()
    agent = DataPulseAgent(use_mock=use_mock)
    print("=" * 68)
    print(f"📊 DataPulse BI 命令行全流程演示 | 当前配置模型: {agent.client.active_model}")
    print(f"📦 已加载电商分析库: {counts}")
    print("=" * 68)

    # 先验证 SQL 安全护栏
    try:
        validate_readonly_sql("DROP TABLE orders;")
    except ValueError as guard_err:
        print(f"🛡️  [安全护栏自检通过] 成功拦截高危语句 -> {guard_err}")

    demo_q = "统计各城市的累计成交总额（排除退款）排名，并给出核心业务建议"
    print(f"\n👤 业务提问: {demo_q}\n")
    async for evt in agent.run_stream(demo_q):
        et, data = evt["event"], evt["data"]
        if et == "step":
            print(f"🔧 [Step {data['step']}] {data['title']}")
            if data.get("sql"):
                print(f"   SQL > {data['sql']}")
        elif et == "sql_result":
            print(f"📋 [查询命中 {len(data['rows'])} 行] 前 3 行预览: {data['rows'][:3]}")
            print(f"📈 [自动图表规格] {data['chart']}")
            print("\n💡 [AI 商业洞察流式输出]:\n", end="", flush=True)
        elif et == "token":
            print(data["text"], end="", flush=True)
        elif et == "done":
            print(f"\n\n✅ 完成（实际使用模型: {data['model']}）")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DataPulse BI - Text-to-SQL Copilot")
    parser.add_argument("--cli", action="store_true", help="在终端运行全流程演示")
    parser.add_argument("--mock", action="store_true", help="使用离线模拟响应（免网络压测）")
    parser.add_argument("--port", type=int, default=8001, help="Web 服务监听端口 (默认 8001)")
    args = parser.parse_args()

    if args.cli:
        asyncio.run(run_cli_demo(use_mock=args.mock))
    else:
        web_app = build_web_app(use_mock=args.mock)
        asyncio.run(web_app.serve(port=args.port))
