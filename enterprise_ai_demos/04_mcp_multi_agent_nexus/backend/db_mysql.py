"""
NexusFlow 企业级 MySQL 数据访问与只读事务隔离层（内置 SQLite 零配置高可用降级兼容）
==================================================================================
专为本地 MySQL + DBeaver 可视化联调打造，同时兼顾零配置开箱即用体验：
1. 自动向上查找 `.env` 读取连接配置（支持环境变量或命令行 `--mysql-password` 覆盖）：
   - MYSQL_HOST     (默认: 127.0.0.1)
   - MYSQL_PORT     (默认: 3306)
   - MYSQL_USER     (默认: root)
   - MYSQL_PASSWORD (默认: 空字符串，请在根目录或 backend/.env 中配置你的本地 MySQL 密码)
   - MYSQL_DATABASE (默认: nexus_enterprise)
2. 双驱动兼容 + 智能无缝降级：
   - 若本地 MySQL 连通成功：使用真实 MySQL（优先 `pymysql`，兼容 `mysql-connector-python`），可在 DBeaver 实时查看表与审批联动。
   - 若本地未配置 `MYSQL_PASSWORD`（如报错 1045 Access denied）或本地未启动 MySQL 服务（且未强制设置 `MYSQL_STRICT=1`）：
     自动平滑切换至同目录下的本地 SQLite 兼容引擎 (`nexus_enterprise.db`)，并完整兼容 `%s` 占位符、`SHOW CREATE TABLE`、
     `CONCAT / SUBSTRING / NOW` 函数及 `mode=ro` 只读连接隔离，确保 `python app.py` 与 `ops_stdio_server.py` 100% 正常启动！
3. 内核级只读隔离：
   - MySQL 模式下通过 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY` 隔离；
   - SQLite 降级模式下通过 `file:...?mode=ro` + `PRAGMA query_only = ON` 物理禁止写操作。
"""
from __future__ import annotations

import os
import random
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
from urllib.parse import quote

BASE_DIR = Path(__file__).resolve().parent
SQLITE_FALLBACK_PATH = BASE_DIR / "nexus_enterprise.db"

# 运行时生效的存储后端模式: None(待探测) | "mysql" | "sqlite"
_ACTIVE_BACKEND: Optional[str] = None
_FALLBACK_WARNED: bool = False


def _load_env_upwards() -> None:
    """从当前 backend 目录向上递归加载 `.env`（优先保留已存在的非空环境变量）"""
    for directory in [BASE_DIR, *BASE_DIR.parents]:
        env_path = directory / ".env"
        if env_path.is_file():
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if (value.startswith('"') and value.endswith('"')) or (
                    value.startswith("'") and value.endswith("'")
                ):
                    value = value[1:-1]
                elif " #" in value:
                    value = value.split(" #", 1)[0].strip()
                if key and not os.environ.get(key):
                    os.environ[key] = value


_load_env_upwards()


def get_mysql_config() -> Dict[str, Any]:
    """读取当前生效的 MySQL 连接参数"""
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", "nexus_enterprise"),
        "charset": "utf8mb4",
    }


def is_sqlite_fallback() -> bool:
    return _ACTIVE_BACKEND == "sqlite" or os.getenv("NEXUS_DB_BACKEND", "").lower() == "sqlite"


def get_mysql_dsn_display() -> str:
    """返回脱敏后的连接串描述，便于日志打印与前端状态栏展示"""
    if is_sqlite_fallback():
        return f"sqlite:///{SQLITE_FALLBACK_PATH.name} (本地MySQL未配密码/未连通，已自动启用SQLite兼容引擎)"
    cfg = get_mysql_config()
    return f"mysql://{cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']}"


def _normalize_value(val: Any) -> Any:
    """将数据库返回的 Decimal / datetime / bytes 等类型标准化为 JSON 友好类型"""
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(val, datetime) else val.isoformat()
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return val


def normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: _normalize_value(v) for k, v in row.items()}


# ======================== SQLite 兼容层（支持 MySQL 语法与只读隔离） ========================

SQLITE_DDL_STATEMENTS: List[str] = [
    """
    CREATE TABLE IF NOT EXISTS regional_orders (
        id INTEGER PRIMARY KEY,
        order_month TEXT NOT NULL,
        city TEXT NOT NULL,
        category TEXT NOT NULL,
        customer_tier TEXT NOT NULL,
        status TEXT NOT NULL,
        revenue REAL NOT NULL,
        profit REAL NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_orders_city_status ON regional_orders (city, status)",
    "CREATE INDEX IF NOT EXISTS idx_orders_month ON regional_orders (order_month)",
    """
    CREATE TABLE IF NOT EXISTS warehouse_inventory (
        id INTEGER PRIMARY KEY,
        city TEXT NOT NULL,
        sku_name TEXT NOT NULL,
        category TEXT NOT NULL,
        stock_qty INTEGER NOT NULL,
        safety_stock INTEGER NOT NULL,
        backlog_orders INTEGER NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_inv_city ON warehouse_inventory (city)",
    """
    CREATE TABLE IF NOT EXISTS sop_documents (
        doc_id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        content TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS hitl_approvals (
        id TEXT PRIMARY KEY,
        action_type TEXT NOT NULL,
        target TEXT NOT NULL,
        amount_or_qty REAL NOT NULL,
        reason TEXT NOT NULL,
        risk_level TEXT NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        decided_at TEXT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_hitl_status_created ON hitl_approvals (status, created_at)",
]

_SHOW_CREATE_RE = re.compile(r"^\s*SHOW\s+CREATE\s+TABLE\s+[`'\"]?([a-zA-Z0-9_]+)[`'\"]?\s*;?\s*$", re.IGNORECASE)


def _register_mysql_compat_functions(conn: sqlite3.Connection) -> None:
    """在 SQLite 连接上注册常用 MySQL 内置函数（CONCAT / SUBSTRING / NOW / CURDATE / IF）"""
    conn.create_function(
        "CONCAT",
        -1,
        lambda *args: "".join("" if a is None else str(a) for a in args),
    )

    def _mysql_substring(s: Any, pos: Any, length: Any = None) -> str:
        if s is None:
            return ""
        text = str(s)
        p = int(pos)
        start = max(p - 1, 0) if p > 0 else max(len(text) + p, 0)
        if length is None:
            return text[start:]
        return text[start : start + max(int(length), 0)]

    conn.create_function("SUBSTRING", 3, _mysql_substring)
    conn.create_function("SUBSTRING", 2, _mysql_substring)
    conn.create_function("NOW", 0, lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    conn.create_function("CURDATE", 0, lambda: datetime.now().strftime("%Y-%m-%d"))
    conn.create_function("IF", 3, lambda cond, t_val, f_val: t_val if cond else f_val)


class _SQLiteCompatDictCursor:
    """模拟 PyMySQL DictCursor 行为的 SQLite 游标适配器（自动转换 `%s` 与 `SHOW CREATE TABLE`）"""

    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn
        self._cur = conn.cursor()
        self._synthetic_rows: Optional[List[Dict[str, Any]]] = None
        self._synthetic_desc: Optional[Tuple[Tuple[str, ...], ...]] = None

    @property
    def description(self) -> Any:
        if self._synthetic_desc is not None:
            return self._synthetic_desc
        return self._cur.description

    @staticmethod
    def _adapt_sql(sql: str, has_params: bool) -> str:
        if has_params and "%s" in sql:
            return sql.replace("%s", "?")
        return sql

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> Any:
        self._synthetic_rows = None
        self._synthetic_desc = None

        m = _SHOW_CREATE_RE.match(sql)
        if m:
            tname = m.group(1)
            self._cur.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                (tname,),
            )
            row = self._cur.fetchone()
            ddl_text = row[0] if row else f"-- Table {tname} not found"
            self._synthetic_rows = [{"Table": tname, "Create Table": ddl_text}]
            self._synthetic_desc = (("Table",), ("Create Table",))
            return 1

        adapted = self._adapt_sql(sql, params is not None)
        if params is not None:
            return self._cur.execute(adapted, tuple(params))
        return self._cur.execute(adapted)

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> Any:
        self._synthetic_rows = None
        self._synthetic_desc = None
        adapted = self._adapt_sql(sql, True)
        return self._cur.executemany(adapted, seq_of_params)

    def _row_to_dict(self, row: sqlite3.Row) -> Dict[str, Any]:
        cols = [d[0] for d in (self._cur.description or [])]
        return {cols[idx]: row[idx] for idx in range(len(cols))}

    def fetchone(self) -> Optional[Dict[str, Any]]:
        if self._synthetic_rows is not None:
            return self._synthetic_rows.pop(0) if self._synthetic_rows else None
        row = self._cur.fetchone()
        return self._row_to_dict(row) if row is not None else None

    def fetchmany(self, size: int = 1) -> List[Dict[str, Any]]:
        if self._synthetic_rows is not None:
            out = self._synthetic_rows[:size]
            self._synthetic_rows = self._synthetic_rows[size:]
            return out
        rows = self._cur.fetchmany(size) or []
        return [self._row_to_dict(r) for r in rows]

    def fetchall(self) -> List[Dict[str, Any]]:
        if self._synthetic_rows is not None:
            out = list(self._synthetic_rows)
            self._synthetic_rows = []
            return out
        rows = self._cur.fetchall() or []
        return [self._row_to_dict(r) for r in rows]

    def close(self) -> None:
        self._cur.close()


def _open_sqlite_connection(readonly: bool = False) -> sqlite3.Connection:
    if readonly and SQLITE_FALLBACK_PATH.exists():
        encoded_path = quote(SQLITE_FALLBACK_PATH.as_posix(), safe="/:")
        uri = f"file:{encoded_path}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10.0)
        conn.execute("PRAGMA query_only = ON")
    else:
        conn = sqlite3.connect(str(SQLITE_FALLBACK_PATH), timeout=10.0)
        conn.execute("PRAGMA journal_mode = WAL")
    _register_mysql_compat_functions(conn)
    return conn


def _activate_sqlite_fallback(reason: Exception) -> None:
    global _ACTIVE_BACKEND, _FALLBACK_WARNED
    _ACTIVE_BACKEND = "sqlite"
    # 写入环境变量，使 stdio MCP 子进程 (ops_stdio_server.py) 直接继承同一 SQLite 引擎
    os.environ["NEXUS_DB_BACKEND"] = "sqlite"
    if not _FALLBACK_WARNED:
        _FALLBACK_WARNED = True
        cfg = get_mysql_config()
        raw_dsn = f"mysql://{cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']}"
        print(
            f"⚠️  本地 MySQL 暂未连通 ({raw_dsn}: {reason})\n"
            f"🔄 已自动无缝降级至本地 SQLite 兼容引擎: {SQLITE_FALLBACK_PATH}\n"
            f"💡 提示：如需切换回本地 MySQL + DBeaver 实时联调，请在根目录 `.env` 中配置 `MYSQL_PASSWORD=你的MySQL密码`（或启动时传 `--mysql-password 你的密码`）。"
        )


# ======================== MySQL / SQLite 统一连接与事务管理 ========================

def _open_raw_mysql_connection(include_db: bool = True, autocommit: bool = False) -> Tuple[str, Any]:
    """打开底层真实 MySQL 连接，返回 `(driver_name, connection)`"""
    cfg = get_mysql_config()
    db_name = cfg["database"] if include_db else None

    last_exc: Optional[Exception] = None
    has_driver = False

    try:
        import pymysql  # type: ignore

        has_driver = True
        conn = pymysql.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            database=db_name,
            charset=cfg["charset"],
            autocommit=autocommit,
            connect_timeout=3,
        )
        return "pymysql", conn
    except ModuleNotFoundError:
        pass
    except Exception as exc:
        last_exc = exc

    if last_exc is None:
        try:
            import mysql.connector  # type: ignore

            has_driver = True
            kwargs: Dict[str, Any] = {
                "host": cfg["host"],
                "port": cfg["port"],
                "user": cfg["user"],
                "password": cfg["password"],
                "charset": cfg["charset"],
                "autocommit": autocommit,
                "connection_timeout": 3,
            }
            if db_name:
                kwargs["database"] = db_name
            conn = mysql.connector.connect(**kwargs)
            return "mysql_connector", conn
        except ModuleNotFoundError:
            pass
        except Exception as exc:
            last_exc = exc

    if not has_driver:
        raise RuntimeError(
            "未检测到 Python MySQL 驱动！请先安装 PyMySQL：pip install pymysql"
        )

    cfg_dsn = f"mysql://{cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']}"
    raise RuntimeError(
        f"连接本地 MySQL 失败 ({cfg_dsn})：{last_exc}\n"
        "请确认本地 MySQL 服务已启动，并在根目录 `.env` 中核对 MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD。"
    ) from last_exc


def _make_dict_cursor(driver: str, conn: Any) -> Any:
    if driver == "sqlite":
        return _SQLiteCompatDictCursor(conn)
    if driver == "pymysql":
        import pymysql.cursors  # type: ignore

        return conn.cursor(pymysql.cursors.DictCursor)
    return conn.cursor(dictionary=True)


@contextmanager
def mysql_cursor(readonly: bool = False, include_db: bool = True) -> Iterator[Any]:
    """
    获取字典游标上下文管理器：
    - 若 MySQL 可用：`readonly=True` 开启 MySQL `READ ONLY` 只读事务隔离；
    - 若自动降级为 SQLite：`readonly=True` 开启 `mode=ro` + `PRAGMA query_only = ON` 只读隔离。
    """
    global _ACTIVE_BACKEND
    strict_mysql = os.getenv("MYSQL_STRICT", "").lower() in ("1", "true", "yes")

    if is_sqlite_fallback():
        conn = _open_sqlite_connection(readonly=readonly)
        cur = _make_dict_cursor("sqlite", conn)
        try:
            yield cur
            if not readonly:
                conn.commit()
        except Exception:
            if not readonly:
                conn.rollback()
            raise
        finally:
            cur.close()
            conn.close()
        return

    try:
        driver, conn = _open_raw_mysql_connection(include_db=include_db, autocommit=False)
        _ACTIVE_BACKEND = "mysql"
    except Exception as exc:
        if strict_mysql:
            raise
        _activate_sqlite_fallback(exc)
        conn = _open_sqlite_connection(readonly=readonly)
        cur = _make_dict_cursor("sqlite", conn)
        try:
            yield cur
            if not readonly:
                conn.commit()
        except Exception:
            if not readonly:
                conn.rollback()
            raise
        finally:
            cur.close()
            conn.close()
        return

    cur = _make_dict_cursor(driver, conn)
    try:
        if readonly:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute("START TRANSACTION READ ONLY")
        yield cur
        if readonly:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def fetch_all(sql: str, params: Optional[Sequence[Any]] = None, readonly: bool = True) -> List[Dict[str, Any]]:
    with mysql_cursor(readonly=readonly) as cur:
        cur.execute(sql, tuple(params) if params else None)
        rows = cur.fetchall() or []
        return [normalize_row(dict(r)) for r in rows]


def fetch_limited_with_columns(
    sql: str,
    max_rows: int = 40,
    readonly: bool = True,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    """执行只读 SQL 并同时返回字段顺序列表与标准化行记录"""
    with mysql_cursor(readonly=readonly) as cur:
        cur.execute(sql)
        cols = [desc[0] for desc in cur.description] if cur.description else []
        raw_rows = cur.fetchmany(max_rows) or []
        rows = [normalize_row(dict(r)) for r in raw_rows]
        return cols, rows


# ======================== 初始化建库、建表与种子数据 ========================

INITIAL_SOPS: List[Tuple[str, str, str, str]] = [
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
        "企业内部所有 AI Agent 必须遵循最小权限原则（Least Privilege）：数据分析 Agent 仅授予 MySQL READ ONLY 只读事务连接；"
        "任何修改库存、发放资金券或创建 P0 事故单的工具必须隔离在独立运维 MCP 服务中，并强制接入人工审批闭环。",
    ),
]

MYSQL_DDL_STATEMENTS: List[str] = [
    """
    CREATE TABLE IF NOT EXISTS regional_orders (
        id INT PRIMARY KEY COMMENT '订单主键ID',
        order_month VARCHAR(16) NOT NULL COMMENT '订单月份 YYYY-MM',
        city VARCHAR(32) NOT NULL COMMENT '所属城市',
        category VARCHAR(64) NOT NULL COMMENT '产品大类',
        customer_tier VARCHAR(32) NOT NULL COMMENT '客户等级 VIP/Enterprise/Standard',
        status VARCHAR(32) NOT NULL COMMENT '履约状态 completed/delayed/refunded',
        revenue DECIMAL(12, 2) NOT NULL COMMENT '订单营收(元)',
        profit DECIMAL(12, 2) NOT NULL COMMENT '订单毛利(元)',
        INDEX idx_orders_city_status (city, status),
        INDEX idx_orders_month (order_month)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='ERP区域经营订单表'
    """,
    """
    CREATE TABLE IF NOT EXISTS warehouse_inventory (
        id INT PRIMARY KEY COMMENT '库存记录ID',
        city VARCHAR(32) NOT NULL COMMENT '仓库所在城市',
        sku_name VARCHAR(128) NOT NULL COMMENT 'SKU商品名称',
        category VARCHAR(64) NOT NULL COMMENT '商品品类',
        stock_qty INT NOT NULL COMMENT '当前在库库存(台)',
        safety_stock INT NOT NULL COMMENT '安全库存红线(台)',
        backlog_orders INT NOT NULL COMMENT '缺货积压订单数',
        INDEX idx_inv_city (city)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='区域核心仓储实时库存表'
    """,
    """
    CREATE TABLE IF NOT EXISTS sop_documents (
        doc_id VARCHAR(32) PRIMARY KEY COMMENT 'SOP文档编号',
        title VARCHAR(200) NOT NULL COMMENT '制度标题',
        category VARCHAR(64) NOT NULL COMMENT '制度分类',
        content TEXT NOT NULL COMMENT '制度条款正文',
        updated_at VARCHAR(32) NOT NULL COMMENT '更新时间'
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='企业SOP合规制度知识库'
    """,
    """
    CREATE TABLE IF NOT EXISTS hitl_approvals (
        id VARCHAR(64) PRIMARY KEY COMMENT '审批单号',
        action_type VARCHAR(64) NOT NULL COMMENT '高危动作类型',
        target VARCHAR(255) NOT NULL COMMENT '作用目标对象',
        amount_or_qty DECIMAL(12, 2) NOT NULL COMMENT '涉及金额(元)或调拨数量(台)',
        reason TEXT NOT NULL COMMENT '申请原因与SOP依据',
        risk_level VARCHAR(16) NOT NULL COMMENT '风险等级 MEDIUM/HIGH',
        status VARCHAR(16) NOT NULL COMMENT '审批状态 PENDING/APPROVED/REJECTED',
        created_at VARCHAR(32) NOT NULL COMMENT '提交时间',
        decided_at VARCHAR(32) NULL COMMENT '审批决策时间',
        INDEX idx_hitl_status_created (status, created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Human-in-the-Loop高危动作审批单表'
    """,
]


def _validate_identifier(ident: str) -> str:
    if not ident or not all(ch.isalnum() or ch == "_" for ch in ident):
        raise ValueError(f"非法的 MySQL 数据库标识符: {ident!r}")
    return ident


def _seed_tables(cur: Any, use_sqlite_ddl: bool) -> Dict[str, int]:
    ddl_list = SQLITE_DDL_STATEMENTS if use_sqlite_ddl else MYSQL_DDL_STATEMENTS
    for ddl in ddl_list:
        cur.execute(ddl)

    cur.execute("SELECT COUNT(*) AS cnt FROM regional_orders")
    if int((cur.fetchone() or {}).get("cnt", 0)) == 0:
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
                if city == "深圳":
                    status = rng.choices(["completed", "delayed", "refunded"], weights=[0.72, 0.21, 0.07], k=1)[0]
                else:
                    status = rng.choices(["completed", "delayed", "refunded"], weights=[0.89, 0.05, 0.06], k=1)[0]
                qty = rng.randint(1, 4)
                rev = round(base_price * qty * rng.uniform(0.9, 1.15), 2)
                prof = round(rev * margin, 2)
                orders_rows.append((oid, m, city, cat_name, tier, status, rev, prof))
                oid += 1

        cur.executemany(
            "INSERT INTO regional_orders (id, order_month, city, category, customer_tier, status, revenue, profit) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            orders_rows,
        )

    cur.execute("SELECT COUNT(*) AS cnt FROM warehouse_inventory")
    if int((cur.fetchone() or {}).get("cnt", 0)) == 0:
        inv_rows = [
            (1, "上海", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 145, 60, 2),
            (2, "深圳", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 18, 65, 29),
            (3, "北京", "DeepEdge AI 推理服务器 X1", "AI推理硬件", 72, 55, 4),
            (4, "杭州", "VisionGlass 智能协作终端", "智能协作终端", 210, 80, 0),
            (5, "深圳", "VisionGlass 智能协作终端", "智能协作终端", 34, 75, 19),
            (6, "广州", "VisionGlass 智能协作终端", "智能协作终端", 64, 60, 6),
        ]
        cur.executemany(
            "INSERT INTO warehouse_inventory (id, city, sku_name, category, stock_qty, safety_stock, backlog_orders) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            inv_rows,
        )

    cur.execute("SELECT COUNT(*) AS cnt FROM sop_documents")
    if int((cur.fetchone() or {}).get("cnt", 0)) == 0:
        now_str = "2026-12-01 09:00:00"
        cur.executemany(
            "INSERT INTO sop_documents (doc_id, title, category, content, updated_at) "
            "VALUES (%s, %s, %s, %s, %s)",
            [(d[0], d[1], d[2], d[3], now_str) for d in INITIAL_SOPS],
        )

    counts: Dict[str, int] = {}
    for table_name in ("regional_orders", "warehouse_inventory", "sop_documents", "hitl_approvals"):
        cur.execute(f"SELECT COUNT(*) AS cnt FROM `{table_name}`")
        counts[table_name] = int((cur.fetchone() or {}).get("cnt", 0))
    return counts


def init_nexus_database() -> Dict[str, int]:
    """
    自动创建 MySQL 数据库 `nexus_enterprise` 及 4 张核心业务表并幂等写入仿真业务数据；
    若本地 MySQL 未配密码或未启动（且未开启 MYSQL_STRICT=1），自动无缝降级初始化 SQLite `nexus_enterprise.db`。
    """
    global _ACTIVE_BACKEND
    cfg = get_mysql_config()
    db_name = _validate_identifier(cfg["database"])
    strict_mysql = os.getenv("MYSQL_STRICT", "").lower() in ("1", "true", "yes")

    if not is_sqlite_fallback():
        try:
            driver, root_conn = _open_raw_mysql_connection(include_db=False, autocommit=True)
            root_cur = _make_dict_cursor(driver, root_conn)
            try:
                root_cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            finally:
                root_cur.close()
                root_conn.close()
            _ACTIVE_BACKEND = "mysql"
        except Exception as exc:
            if strict_mysql:
                raise
            _activate_sqlite_fallback(exc)

    with mysql_cursor(readonly=False) as cur:
        return _seed_tables(cur, use_sqlite_ddl=is_sqlite_fallback())
