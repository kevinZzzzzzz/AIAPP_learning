"""
NexusFlow 企业级 MySQL 数据访问与只读事务隔离层
================================================
专为本地 MySQL + DBeaver 可视化联调打造：
1. 自动向上查找 `.env` 读取连接配置（支持环境变量或命令行覆盖）：
   - MYSQL_HOST     (默认: 127.0.0.1)
   - MYSQL_PORT     (默认: 3306)
   - MYSQL_USER     (默认: root)
   - MYSQL_PASSWORD (默认: 空字符串，请在根目录 .env 中配置你的本地密码)
   - MYSQL_DATABASE (默认: nexus_enterprise)
2. 双驱动兼容：优先使用 `pymysql`，若环境安装了 `mysql-connector-python` 也可自动兼容。
3. 内核级只读隔离：通过 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY`
   替代原 SQLite `mode=ro`，确保数据分析 Agent 在数据库事务层物理禁止任何写操作。
"""
from __future__ import annotations

import os
import random
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

BASE_DIR = Path(__file__).resolve().parent


def _load_env_upwards() -> None:
    """从当前 backend 目录向上递归加载 `.env`（优先保留已存在的环境变量）"""
    for directory in [BASE_DIR, *BASE_DIR.parents]:
        env_path = directory / ".env"
        if env_path.is_file():
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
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


def get_mysql_dsn_display() -> str:
    """返回脱敏后的连接串描述，便于日志打印与 DBeaver 对照"""
    cfg = get_mysql_config()
    return f"mysql://{cfg['user']}@{cfg['host']}:{cfg['port']}/{cfg['database']}"


def _normalize_value(val: Any) -> Any:
    """将 MySQL 返回的 Decimal / datetime / bytes 等类型标准化为 JSON 友好类型"""
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(val, datetime) else val.isoformat()
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return val


def normalize_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {k: _normalize_value(v) for k, v in row.items()}


def _open_raw_connection(include_db: bool = True, autocommit: bool = False) -> Tuple[str, Any]:
    """打开底层 MySQL 连接，返回 `(driver_name, connection)`"""
    cfg = get_mysql_config()
    db_name = cfg["database"] if include_db else None

    try:
        import pymysql  # type: ignore

        conn = pymysql.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            database=db_name,
            charset=cfg["charset"],
            autocommit=autocommit,
            connect_timeout=5,
        )
        return "pymysql", conn
    except ModuleNotFoundError:
        pass
    except Exception as exc:
        raise RuntimeError(
            f"连接本地 MySQL 失败 ({get_mysql_dsn_display()})：{exc}\n"
            "请确认本地 MySQL 服务已启动，并在根目录 `.env` 中核对 MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD。"
        ) from exc

    try:
        import mysql.connector  # type: ignore

        kwargs: Dict[str, Any] = {
            "host": cfg["host"],
            "port": cfg["port"],
            "user": cfg["user"],
            "password": cfg["password"],
            "charset": cfg["charset"],
            "autocommit": autocommit,
            "connection_timeout": 5,
        }
        if db_name:
            kwargs["database"] = db_name
        conn = mysql.connector.connect(**kwargs)
        return "mysql_connector", conn
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "未检测到 Python MySQL 驱动！请先在当前 Python 环境中安装 PyMySQL：\n"
            "  pip install pymysql"
        ) from exc
    except Exception as exc:
        raise RuntimeError(
            f"连接本地 MySQL 失败 ({get_mysql_dsn_display()})：{exc}\n"
            "请确认本地 MySQL 服务已启动，并在根目录 `.env` 中核对 MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD。"
        ) from exc


def _make_dict_cursor(driver: str, conn: Any) -> Any:
    if driver == "pymysql":
        import pymysql.cursors  # type: ignore

        return conn.cursor(pymysql.cursors.DictCursor)
    return conn.cursor(dictionary=True)


@contextmanager
def mysql_cursor(readonly: bool = False, include_db: bool = True) -> Iterator[Any]:
    """
    获取字典游标上下文管理器：
    - `readonly=True` 时开启 MySQL 会话级 `READ ONLY` 只读事务隔离，结束时强制 `ROLLBACK`；
    - `readonly=False` 时正常开启读写事务，无异常自动 `COMMIT`，异常自动 `ROLLBACK`。
    """
    driver, conn = _open_raw_connection(include_db=include_db, autocommit=False)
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

DDL_STATEMENTS: List[str] = [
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


def init_nexus_database() -> Dict[str, int]:
    """
    自动创建 MySQL 数据库 `nexus_enterprise`（若不存在）及 4 张核心业务表，并幂等写入仿真业务数据。
    在 DBeaver 中刷新即可看到带完整中文注释的表结构与数据。
    """
    cfg = get_mysql_config()
    db_name = _validate_identifier(cfg["database"])

    # 1) 先以不指定库模式连接 MySQL，确保目标 Database 存在
    driver, root_conn = _open_raw_connection(include_db=False, autocommit=True)
    root_cur = _make_dict_cursor(driver, root_conn)
    try:
        root_cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
            "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
    finally:
        root_cur.close()
        root_conn.close()

    # 2) 连接目标库，幂等建表与初始化种子数据
    with mysql_cursor(readonly=False) as cur:
        for ddl in DDL_STATEMENTS:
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
