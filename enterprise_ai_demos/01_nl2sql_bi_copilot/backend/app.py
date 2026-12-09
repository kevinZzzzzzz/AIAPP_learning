"""
项目一：DataPulse BI —— 企业级对话式商业智能与数据看板 Copilot
======================================================================
核心技术栈与工业级特性：
1. Text-to-SQL Agent 循环：基于 `deepseek-flash` Function Calling，自动探查数据库表结构 → 编写 SQL → 执行分析。
2. SQL 安全护栏（Guardrail）+ 只读连接：正则词法拦截写操作/注入语句，并使用 SQLite URI `mode=ro` 物理级只读隔离。
3. SQL 错误自愈（Self-Correction）：若模型写出错误列名或语法，自动把数据库报错喂回模型重写 SQL。
4. Generative UI 动态图表：后端推送实时 SSE 事件流（思考过程 → SQL 代码 → 数据表格 → 图表规格 → 流式商业归因洞察）。

运行方式（前后端分离架构）：
- 启动后端 API + SSE 服务:  python3 backend/app.py          (默认监听 http://127.0.0.1:8001)
- 终端命令行全流程实测  :  python3 backend/app.py --cli    (直接调用 .env 中的 deepseek-flash)
- 启动独立 React 前端   :  cd frontend && pnpm dev         (访问 http://localhost:8881)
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

# 当前文件位于 <project>/backend/app.py，向上两级即为 enterprise_ai_demos 根目录（用于加载共享 common 包）
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR.parent.parent))

from common import DeepSeekClient, LLMResponse, MiniApp, ToolCallItem  # noqa: E402

# SQLite 业务数据库文件存放在 backend 目录下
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
    """使用 SQLite URI mode=ro 物理只读连接读取所有表 DDL 与 2 行采样数据，供 Agent 理解真实字段"""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()
    # 从系统目录表查出所有表名和建表语句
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
    """双重安全防线执行 SQL：1) validate_readonly_sql 词法拦截；2) mode=ro 文件句柄级只读隔离"""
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
        # 捕获 SQL 语法/列名错误并返回结构化报错，交由上层 Agent 循环触发 Self-Correction 重写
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
    {
        "type": "function",
        "function": {
            "name": "get_city_weather",
            "description": "查询指定城市的天气情况（温度、天气状况、湿度与穿衣/出行建议）。当用户询问某个城市的天气时调用此工具。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名称，例如：上海、北京、深圳、杭州",
                    },
                    "date": {
                        "type": "string",
                        "description": "查询日期，例如：今天、明天，或 YYYY-MM-DD（默认：今天）",
                    },
                },
                "required": ["city"],
            },
        },
    },
]


def get_weather_info(city: str, date: str = "今天") -> Dict[str, Any]:
    """查询城市天气（内置演示数据；生产环境可替换为真实天气 API 请求）"""
    preset_weather = {
        "上海": {"condition": "多云转晴", "temp_c": "14~21°C", "humidity": "58%", "wind": "东风 3 级"},
        "北京": {"condition": "晴", "temp_c": "5~16°C", "humidity": "32%", "wind": "北风 2 级"},
        "深圳": {"condition": "晴间多云", "temp_c": "21~27°C", "humidity": "66%", "wind": "东南风 2 级"},
        "杭州": {"condition": "小雨转阴", "temp_c": "12~18°C", "humidity": "74%", "wind": "东北风 3 级"},
        "广州": {"condition": "多云", "temp_c": "20~26°C", "humidity": "70%", "wind": "南风 2 级"},
        "成都": {"condition": "阴天", "temp_c": "11~17°C", "humidity": "68%", "wind": "微风"},
    }
    clean_city = city.strip().rstrip("市")
    info = preset_weather.get(
        clean_city,
        {"condition": "晴间多云", "temp_c": "15~22°C", "humidity": "55%", "wind": "微风"},
    )
    return {
        "city": clean_city or city,
        "date": date or "今天",
        **info,
        "note": "当前为本地演示天气数据",
    }

SYSTEM_PROMPT = """你是 DataPulse 企业级商业智能（ChatBI）首席数据分析师。
你可以调用工具查询公司的 SQLite 电商经营数据库（时间范围：2026-06 至 2026-11）。

工作准则：
1. 先调用 `inspect_database_schema` 了解表结构（包含 customers, products, orders, order_items 四张表）。
2. 调用 `execute_bi_sql` 执行精准的 SQL 查询，并指定合适的图表类型（趋势选 line，对比/TopN选 bar，渠道/品类占比选 donut）。
   - 注意：统计成交额（GMV）或利润时，默认加 `WHERE o.status = 'completed'` 排除退款订单（除非用户专门问退款率）。
   - 数值字段建议用 `ROUND(..., 2)` 保留两位小数。
   - 如果 SQL 报错，请仔细阅读返回的错误信息并修正重写 SQL！
3. 拿到真实查询数据后，输出一份结构清晰、有洞察力的中文商业分析简报（包含：核心发现、关键数字高亮、经营建议）。严禁编造数据！
4. 如果用户询问城市天气，请调用 `get_city_weather` 工具获取天气信息后再作答。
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
                    print(f"schema_text: {schema_text}")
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
                elif tc.name == "get_city_weather":
                    city = str(args.get("city") or "上海")
                    date = str(args.get("date") or "今天")
                    yield {
                        "event": "step",
                        "data": {"step": step_idx + 1, "tool": tc.name, "title": f"查询 {city} ({date}) 的天气信息"},
                    }
                    weather_res = get_weather_info(city=city, date=date)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(weather_res, ensure_ascii=False),
                        }
                    )
                else:
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": f"未知工具: {tc.name}"})

        yield {"event": "done", "data": {"model": self.client.active_model}}


# ======================== 4. 前后端分离 API 服务挂载（纯后端接口层） ========================

# 访问后端根路径时的轻量级 API 服务引导页（前端 UI 已独立拆分至 ../frontend React 工程）
BACKEND_STATUS_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8" /><title>DataPulse BI · Backend API Server</title>
<style>
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #0b1020; color: #e8eeff; display: flex; align-items: center; justify-content: center; min-height: 100vh; }
  .box { max-width: 620px; background: #131b33; border: 1px solid #27345c; border-radius: 14px; padding: 28px 32px; line-height: 1.7; }
  code { background: #090e1c; color: #22d3ee; padding: 2px 7px; border-radius: 5px; }
  a { color: #4f8cff; }
</style></head>
<body><div class="box">
  <h2>📊 DataPulse BI 后端 API 服务运行中 (Port 8001)</h2>
  <p>当前工程已完成<b>前后端分离</b>，前端采用 <code>kevinzzz-cli (react-ts-vite)</code> 构建。</p>
  <ul>
    <li><code>GET  /api/meta</code> —— 获取当前激活模型与电商 4 张核心表行数统计</li>
    <li><code>POST /api/query_stream</code> —— Text-to-SQL + 图表规格 + 归因报告 SSE 流式端点</li>
  </ul>
  <p>👉 请启动前端开发服务器访问完整交互看板：<a href="http://localhost:8881" target="_blank">http://localhost:8881</a></p>
</div></body></html>
"""


def build_web_app(use_mock: bool = False) -> MiniApp:
    """构建前后端分离的 DataPulse BI 后端实例（内置全套 CORS 跨域支持，供 React 前端直连或代理调用）"""
    counts = init_bi_database()
    agent = DataPulseAgent(use_mock=use_mock)
    app = MiniApp("DataPulse ChatBI 后端 API 服务")
    app.set_html(BACKEND_STATUS_HTML)

    @app.get("/api/meta")
    async def meta(_: Dict[str, Any]) -> Dict[str, Any]:
        """返回当前使用的 LLM 模型名称及数据库各核心业务表记录数"""
        return {"model": agent.client.active_model, "counts": counts}

    @app.sse("/api/query_stream", method="POST")
    async def query_stream(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """接收前端自然语言问题，通过 POST + SSE 实时流式推送 step / sql_error / sql_result / token / done 事件"""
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

    print(f"args.cli: {args.cli}")
    if args.cli:
        asyncio.run(run_cli_demo(use_mock=args.mock))
    else:
        web_app = build_web_app(use_mock=args.mock)
        asyncio.run(web_app.serve(port=args.port))
