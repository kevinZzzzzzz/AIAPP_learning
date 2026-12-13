"""
SQLAlchemy 2.0 企业级 MySQL 双连接池管理（读写分离 + Text-to-SQL 内核级只读事务隔离）
======================================================================================
- `rw_engine` / `SessionLocal`：供常规确定性 CRUD（会话存储、知识切片入库、审批事务修改库存）使用；
- `ro_engine` / `execute_readonly_sql`：专供 AI Text-to-SQL 工具使用，强制开启 MySQL `READ ONLY` 只读事务并在结束时 `ROLLBACK`。
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.models import (
    Base,
    BizRegionalOrder,
    BizWarehouseInventory,
    KBDocument,
    KBDocumentChunk,
)

rw_engine = create_engine(
    settings.sqlalchemy_rw_url,
    pool_pre_ping=True,
    pool_size=8,
    max_overflow=16,
    pool_recycle=1800,
)

ro_engine = create_engine(
    settings.sqlalchemy_ro_url,
    pool_pre_ping=True,
    pool_size=4,
    max_overflow=8,
    pool_recycle=1800,
)

SessionLocal = sessionmaker(bind=rw_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def _normalize_cell(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.strftime("%Y-%m-%d %H:%M:%S") if isinstance(val, datetime) else val.isoformat()
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return val


def inspect_business_tables_ddl() -> str:
    """读取允许 AI 查询的 ERP 业务表结构与 2 行真实采样"""
    parts: List[str] = []
    with ro_engine.connect() as conn:
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        conn.execute(text("START TRANSACTION READ ONLY"))
        try:
            for tbl in ("biz_regional_orders", "biz_warehouse_inventory"):
                ddl_res = conn.execute(text(f"SHOW CREATE TABLE `{tbl}`")).mappings().first() or {}
                ddl_sql = ddl_res.get("Create Table") or ""
                sample_res = conn.execute(text(f"SELECT * FROM `{tbl}` LIMIT 2"))
                cols = list(sample_res.keys())
                rows = [{k: _normalize_cell(v) for k, v in dict(r).items()} for r in sample_res.mappings().all()]
                parts.append(f"表 `{tbl}`:\n{ddl_sql}\n采样行({cols}): {rows}")
        finally:
            conn.rollback()
    return "\n\n".join(parts)


def execute_readonly_sql(safe_sql: str, max_rows: int = 40) -> Tuple[List[str], List[Dict[str, Any]]]:
    """在 MySQL READ ONLY 只读事务隔离下执行 AI 生成的 SELECT 语句"""
    with ro_engine.connect() as conn:
        conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        conn.execute(text("START TRANSACTION READ ONLY"))
        try:
            result = conn.execute(text(safe_sql))
            cols = list(result.keys())
            fetched = result.mappings().fetchmany(max_rows)
            rows = [{k: _normalize_cell(v) for k, v in dict(r).items()} for r in fetched]
            return cols, rows
        finally:
            conn.rollback()


SEED_SOPS = [
    (
        "DOC-01",
        "OPS",
        "极端天气履约延误与 VIP 应急赔付标准",
        "供应链履约",
        "【第一章 暴雨台风应急响应】当分拨中心所在城市遭遇暴雨或台风预警，预计订单履约延误超过 12 小时（SLA HIGH 风险）时，需立即启动客户关怀预案。\n\n"
        "【第二章 赔付阈值与审批红线】针对受影响的 VIP 客户每单发放 200 元算力代金券；若单批次赔付总额超过 5000 元，属于 HIGH 高风险资金支出，必须通过 Human-in-the-Loop 提交审批单由 admin 管理员批准，严禁 Agent 自动扣款。",
    ),
    (
        "DOC-02",
        "ALL",
        "核心仓安全库存红线与跨仓紧急调拨 SOP",
        "仓储管理",
        "【调拨触发条件】当任意城市核心仓的 AI 推理服务器或智能终端在库量（stock_qty）低于安全库存（safety_stock）80%，且存在缺货积压单（backlog_orders > 10）时触发。\n\n"
        "【调拨执行规范】优先从上海华东总仓或杭州高库存中心仓发起 emergency_transfer 跨仓调拨，建议单次调拨数量补足至安全库存的 1.5 倍，审批通过后实时更新 MySQL 库存表。",
    ),
    (
        "DOC-03",
        "FINANCE",
        "高管薪酬激励与年度财务毛利核算机密细则（仅财务/Admin可见）",
        "财务机密",
        "【部门权限隔离测试文档】企业云订阅业务线年度毛利率核算基准为 76%，核心大区负责人季度奖金系数与净履约率挂钩；本文档 dept_id=FINANCE，普通供应链（OPS）角色检索时将被前置标量过滤器自动屏蔽。",
    ),
]


def init_mysql_schema_and_seed() -> Dict[str, int]:
    """首次启动时自动创建 `enterprise_ai_prod` 数据库、7 张标准表并幂等写入仿真业务与知识切片数据"""
    db_name = settings.mysql_database
    if not db_name.replace("_", "").isalnum():
        raise ValueError(f"非法的数据库名: {db_name}")

    # 1. 连接 MySQL Server 确保目标 Database 已创建
    server_engine = create_engine(settings.sqlalchemy_server_url, isolation_level="AUTOCOMMIT")
    try:
        with server_engine.connect() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
    finally:
        server_engine.dispose()

    # 2. 使用 SQLAlchemy ORM 创建全部表与索引
    Base.metadata.create_all(bind=rw_engine)

    # 3. 幂等灌入 ERP 业务种子数据与知识库切片数据
    with SessionLocal() as db:
        if db.query(BizRegionalOrder).count() == 0:
            rng = random.Random(202612)
            cities = ["上海", "深圳", "北京", "杭州", "广州", "成都"]
            weights = [0.25, 0.24, 0.20, 0.13, 0.10, 0.08]
            cats = [("AI推理服务器", 6800.0, 0.42), ("企业云订阅", 15800.0, 0.76), ("智能协作终端", 1999.0, 0.50)]
            months = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
            tiers = ["VIP", "Enterprise", "Standard"]

            orders_batch: List[BizRegionalOrder] = []
            for m_idx, month in enumerate(months):
                for _ in range(40 + m_idx * 8):
                    city = rng.choices(cities, weights=weights, k=1)[0]
                    cat_name, price, margin = rng.choice(cats)
                    tier = rng.choices(tiers, weights=[0.28, 0.37, 0.35], k=1)[0]
                    status = (
                        rng.choices(["completed", "delayed", "refunded"], weights=[0.70, 0.23, 0.07], k=1)[0]
                        if city == "深圳"
                        else rng.choices(["completed", "delayed", "refunded"], weights=[0.89, 0.05, 0.06], k=1)[0]
                    )
                    qty = rng.randint(1, 4)
                    rev = round(price * qty * rng.uniform(0.92, 1.12), 2)
                    orders_batch.append(
                        BizRegionalOrder(
                            order_month=month,
                            city=city,
                            category=cat_name,
                            customer_tier=tier,
                            status=status,
                            revenue=rev,
                            profit=round(rev * margin, 2),
                        )
                    )
            db.add_all(orders_batch)

        if db.query(BizWarehouseInventory).count() == 0:
            db.add_all(
                [
                    BizWarehouseInventory(id=1, city="上海", sku_name="DeepEdge AI 推理服务器 X1", category="AI推理服务器", stock_qty=150, safety_stock=60, backlog_orders=2),
                    BizWarehouseInventory(id=2, city="深圳", sku_name="DeepEdge AI 推理服务器 X1", category="AI推理服务器", stock_qty=16, safety_stock=65, backlog_orders=31),
                    BizWarehouseInventory(id=3, city="北京", sku_name="DeepEdge AI 推理服务器 X1", category="AI推理服务器", stock_qty=74, safety_stock=55, backlog_orders=3),
                    BizWarehouseInventory(id=4, city="杭州", sku_name="VisionGlass 智能协作终端", category="智能协作终端", stock_qty=195, safety_stock=80, backlog_orders=0),
                    BizWarehouseInventory(id=5, city="深圳", sku_name="VisionGlass 智能协作终端", category="智能协作终端", stock_qty=32, safety_stock=75, backlog_orders=18),
                ]
            )

        if db.query(KBDocument).count() == 0:
            for doc_uid, dept_id, title, category, full_text in SEED_SOPS:
                paragraphs = [p.strip() for p in full_text.split("\n\n") if p.strip()]
                file_hash = hashlib.sha256(full_text.encode("utf-8")).hexdigest()
                db.add(
                    KBDocument(
                        doc_uid=doc_uid,
                        tenant_id="default",
                        dept_id=dept_id,
                        title=title,
                        category=category,
                        file_sha256=file_hash,
                        parse_status="INDEXED",
                        chunk_count=len(paragraphs),
                    )
                )
                for idx, para in enumerate(paragraphs):
                    c_hash = hashlib.sha256(para.encode("utf-8")).hexdigest()
                    db.add(
                        KBDocumentChunk(
                            chunk_uid=f"{doc_uid}_CHK_{idx + 1:02d}",
                            doc_uid=doc_uid,
                            chunk_index=idx + 1,
                            section_path=f"{title} > 第{idx + 1}段",
                            content=para,
                            token_count=max(10, int(len(para) * 0.65)),
                            content_hash=c_hash,
                            is_active=True,
                        )
                    )

        db.commit()

        return {
            "orders": db.query(BizRegionalOrder).count(),
            "inventory": db.query(BizWarehouseInventory).count(),
            "documents": db.query(KBDocument).count(),
            "chunks": db.query(KBDocumentChunk).count(),
        }
