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
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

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


# ======================== 3. 天气查询工具与 DataPulse BI Agent 核心引擎 ========================

# 常用城市经纬度与离线兜底天气（覆盖 BI 库内全部业务城市及常见城市，断网/离线环境也可稳定运行）
CITY_WEATHER_PRESETS: Dict[str, Tuple[float, float, float, str, int, float]] = {
    # 城市: (纬度, 经度, 兜底摄氏度, 兜底天气状况, 兜底湿度%, 兜底风速km/h)
    "上海": (31.2304, 121.4737, 16.5, "多云", 68, 13.2),
    "北京": (39.9042, 116.4074, 8.0, "晴朗", 36, 15.0),
    "深圳": (22.5431, 114.0579, 24.5, "多云间晴", 74, 11.5),
    "杭州": (30.2741, 120.1551, 15.0, "阴转多云", 71, 9.8),
    "广州": (23.1291, 113.2644, 23.8, "阵雨", 78, 10.4),
    "成都": (30.5728, 104.0668, 14.2, "阴天", 80, 6.5),
    "武汉": (30.5928, 114.3055, 13.5, "晴朗", 62, 10.0),
    "南京": (32.0603, 118.7969, 14.0, "多云", 64, 12.1),
    "重庆": (29.5630, 106.5516, 15.8, "薄雾", 82, 5.4),
    "西安": (34.3416, 108.9398, 10.2, "晴朗", 45, 9.2),
    "东京": (35.6762, 139.6503, 14.8, "多云", 58, 14.0),
}


def _wmo_code_to_zh(code: int) -> str:
    """将 Open-Meteo WMO 天气代码映射为中文描述"""
    if code == 0:
        return "晴朗"
    if code in (1, 2, 3):
        return "多云"
    if code in (45, 48):
        return "有雾"
    if 51 <= code <= 67:
        return "降雨"
    if 71 <= code <= 77:
        return "降雪"
    if 80 <= code <= 82:
        return "阵雨"
    if 95 <= code <= 99:
        return "雷阵雨"
    return "阴天"


def _format_temp(temp_c: float, unit: str) -> str:
    if unit == "fahrenheit":
        return f"{round(temp_c * 9 / 5 + 32, 1)}°F"
    return f"{round(temp_c, 1)}°C"


def query_city_weather(city: str, unit: str = "celsius", use_mock: bool = False) -> Dict[str, Any]:
    """查询指定城市实时天气（优先请求 Open-Meteo 免密钥实时接口，网络受限时自动降级为内置数据）"""
    raw_city = (city or "").strip()
    norm_city = raw_city[:-1] if len(raw_city) > 2 and raw_city.endswith("市") else raw_city
    unit = "fahrenheit" if unit == "fahrenheit" else "celsius"

    if not norm_city:
        return {"ok": False, "error": "城市名称不能为空"}

    lat: Optional[float] = None
    lon: Optional[float] = None
    preset = CITY_WEATHER_PRESETS.get(norm_city)
    if preset:
        lat, lon = preset[0], preset[1]

    if not use_mock:
        try:
            # 若不在预设坐标表中，先通过 Open-Meteo Geocoding 动态解析城市经纬度
            if lat is None or lon is None:
                geo_url = (
                    "https://geocoding-api.open-meteo.com/v1/search?"
                    + urllib.parse.urlencode({"name": norm_city, "count": 1, "language": "zh", "format": "json"})
                )
                with urllib.request.urlopen(geo_url, timeout=2.5) as geo_resp:
                    geo_data = json.loads(geo_resp.read().decode("utf-8"))
                    results = geo_data.get("results") or []
                    if results:
                        lat = float(results[0]["latitude"])
                        lon = float(results[0]["longitude"])

            if lat is not None and lon is not None:
                weather_url = (
                    "https://api.open-meteo.com/v1/forecast?"
                    + urllib.parse.urlencode(
                        {
                            "latitude": lat,
                            "longitude": lon,
                            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                            "timezone": "auto",
                        }
                    )
                )
                with urllib.request.urlopen(weather_url, timeout=2.5) as w_resp:
                    w_data = json.loads(w_resp.read().decode("utf-8"))
                    cur = w_data.get("current") or {}
                    temp_c = float(cur.get("temperature_2m", 20.0))
                    cond = _wmo_code_to_zh(int(cur.get("weather_code", 1)))
                    return {
                        "ok": True,
                        "city": norm_city,
                        "temperature": _format_temp(temp_c, unit),
                        "condition": cond,
                        "humidity": f"{cur.get('relative_humidity_2m', 60)}%",
                        "wind_speed": f"{cur.get('wind_speed_10m', 10.0)} km/h",
                        "source": "open-meteo-live",
                    }
        except Exception:
            # 离线或外网超时，自动走下方兜底数据保障流程不断链
            pass

    if preset:
        _, _, temp_c, cond, humidity, wind = preset
        return {
            "ok": True,
            "city": norm_city,
            "temperature": _format_temp(temp_c, unit),
            "condition": cond,
            "humidity": f"{humidity}%",
            "wind_speed": f"{wind} km/h",
            "source": "builtin-fallback",
        }

    return {
        "ok": True,
        "city": norm_city,
        "temperature": _format_temp(20.0, unit),
        "condition": "多云",
        "humidity": "60%",
        "wind_speed": "10.0 km/h",
        "source": "builtin-default",
    }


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
            "name": "get_weather",
            "description": "查询指定城市的当前实时天气信息（气温、天气状况、湿度、风速）。当用户询问某城市天气，或需要结合城市天气分析区域销售/履约/营销策略时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名称，例如：上海、北京、深圳、杭州、广州、成都",
                    },
                    "unit": {
                        "type": "string",
                        "enum": ["celsius", "fahrenheit"],
                        "description": "温度单位：celsius（摄氏度，默认）或 fahrenheit（华氏度）",
                    },
                },
                "required": ["city"],
            },
        },
    },
]

SYSTEM_PROMPT = """你是 DataPulse 企业级商业智能（ChatBI）首席数据分析师。
你可以调用工具查询公司的 SQLite 电商经营数据库（时间范围：2026-06 至 2026-11），也可以调用天气工具获取城市实时天气。

工作准则：
1. 涉及业务经营数据查询时，先调用 `inspect_database_schema` 了解表结构（包含 customers, products, orders, order_items 四张表）。
2. 调用 `execute_bi_sql` 执行精准的 SQL 查询，并指定合适的图表类型（趋势选 line，对比/TopN选 bar，渠道/品类占比选 donut）。
   - 注意：统计成交额（GMV）或利润时，默认加 `WHERE o.status = 'completed'` 排除退款订单（除非用户专门问退款率）。
   - 数值字段建议用 `ROUND(..., 2)` 保留两位小数。
   - 如果 SQL 报错，请仔细阅读返回的错误信息并修正重写 SQL！
3. 当用户询问天气，或要求结合城市天气与销售数据进行联动分析时，调用 `get_weather` 获取对应城市的实时天气。
4. 拿到真实查询数据后，输出一份结构清晰、有洞察力的中文分析回复（涉及商业数据时包含：核心发现、关键数字高亮、经营建议）。严禁编造数据！
"""


def _build_offline_mock():
    """离线自检模拟（仅在加 --mock 参数跑自动化测试时使用）"""
    def responder(messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]) -> LLMResponse:
        user_q = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        asks_weather = any(k in user_q.lower() for k in ("天气", "气温", "温度", "weather"))
        asks_bi = any(k in user_q for k in ("成交", "营收", "销售", "利润", "订单", "城市", "趋势", "排名", "产品"))
        if tools and asks_weather and not asks_bi and len(tool_msgs) == 0:
            target_city = next((c for c in CITY_WEATHER_PRESETS if c in user_q), "上海")
            return LLMResponse(
                tool_calls=[
                    ToolCallItem(
                        id="call_weather",
                        name="get_weather",
                        arguments_raw=json.dumps({"city": target_city}, ensure_ascii=False),
                    )
                ],
                model_used="deepseek-flash(mock)",
            )
        if tools and len(tool_msgs) == 0:
            return LLMResponse(
                tool_calls=[ToolCallItem(id="call_schema", name="inspect_database_schema", arguments_raw="{}")],
                model_used="deepseek-flash(mock)",
            )
        if tools and len(tool_msgs) == 1 and tool_msgs[0].get("tool_call_id") == "call_schema":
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
        self.use_mock = use_mock
        self.client = DeepSeekClient(mock_responder=_build_offline_mock() if use_mock else None)

    async def run_stream(self, question: str) -> AsyncIterator[Dict[str, Any]]:
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ]
        weather_requested = any(
            k in question.lower() for k in ("天气", "气温", "温度", "下雨", "降雨", "风力", "weather")
        )
        weather_called = False

        yield {"event": "status", "data": {"message": f"正在连接 {self.client.active_model} 分析问题..."}}

        for step_idx in range(6):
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

                elif tc.name == "get_weather":
                    city = str(args.get("city", "")).strip()
                    unit = str(args.get("unit", "celsius")).strip()
                    weather_res = await asyncio.to_thread(query_city_weather, city, unit, self.use_mock)
                    weather_called = True
                    summary_badge = (
                        f"{weather_res['city']} · {weather_res['temperature']} {weather_res['condition']}"
                        if weather_res.get("ok")
                        else f"{city} · 查询失败"
                    )
                    yield {
                        "event": "step",
                        "data": {
                            "step": step_idx + 1,
                            "tool": tc.name,
                            "title": f"查询城市实时天气 ({summary_badge})",
                        },
                    }
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(weather_res, ensure_ascii=False),
                        }
                    )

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
                        # 查询成功后，将结果写回上下文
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
                        # 若已是当前批次最后一个 tool_call，且无需继续调用天气工具，则直接流式生成最终报告
                        if tc == resp.tool_calls[-1] and (not weather_requested or weather_called):
                            yield {"event": "status", "data": {"message": "数据查询完毕，正在流式生成商业归因报告..."}}
                            summary_prompt = (
                                "请基于以上真实 SQL 查询结果与城市天气信息，用 Markdown 输出简洁专业的联动分析报告（包含核心指标、天气影响/归因分析与可执行建议）。"
                                if weather_called
                                else "请基于以上真实 SQL 查询结果，用 Markdown 输出简洁专业的商业洞察报告（包含核心指标、归因分析与可执行建议）。"
                            )
                            summary_messages = messages + [{"role": "user", "content": summary_prompt}]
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
