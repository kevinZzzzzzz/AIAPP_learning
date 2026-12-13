"""
SQLAlchemy 2.0 企业级 MySQL 双连接池管理（真实连接本地 MySQL + 读写分离 + 内核级只读事务 + LLMOps 视图）
========================================================================================================
- `rw_engine` / `SessionLocal`：处理会话落库、知识切片入库、MCP 审计日志、HITL 审批改库存与评测记录；
- `ro_engine` / `execute_readonly_sql`：专供 AI Text-to-SQL 工具使用，强制 `SET SESSION TRANSACTION READ ONLY` + `START TRANSACTION READ ONLY`；
- `check_mysql_live_health`：实时执行 SQL 探针返回本机 MySQL 版本号（如 8.4.11）、当前库名、连接账号及只读事务隔离校验结果。
"""
from __future__ import annotations

import hashlib
import random
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Tuple

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.models import (
    AIChatMessage,
    AIChatSession,
    AIEvalRun,
    AIHitlApproval,
    AIMcpAuditLog,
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


def check_mysql_live_health() -> Dict[str, Any]:
    """实时探测本地 MySQL 读写连接池与只读连接池状态（供前端顶部状态栏与 DBeaver 对照）"""
    t0 = time.perf_counter()
    with rw_engine.connect() as rw_conn:
        row = rw_conn.execute(
            text("SELECT VERSION() AS ver, DATABASE() AS db_name, CURRENT_USER() AS cur_user, @@port AS port")
        ).mappings().first() or {}

    with ro_engine.connect() as ro_conn:
        ro_conn.execute(text("SET SESSION TRANSACTION READ ONLY"))
        ro_conn.execute(text("START TRANSACTION READ ONLY"))
        try:
            ro_flag = ro_conn.execute(text("SELECT @@transaction_read_only AS ro")).scalar()
        finally:
            ro_conn.rollback()

    ping_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "connected": True,
        "mysql_version": str(row.get("ver", "")),
        "database": str(row.get("db_name", settings.mysql_database)),
        "current_user": str(row.get("cur_user", "")),
        "port": int(row.get("port", settings.mysql_port)),
        "readonly_tx_isolated": bool(ro_flag),
        "ping_ms": ping_ms,
    }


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
                parts.append(f"MySQL 表 `{tbl}`:\n{ddl_sql}\n采样行({cols}): {rows}")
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
        "【第一章 暴雨台风应急响应】当分拨中心所在城市遭遇暴雨或台风橙色及以上预警，预计订单履约延误超过 12 小时（SLA HIGH 风险）时，需立即启动客户关怀预案并同步企微/飞书告警群。\n\n"
        "【第二章 赔付阈值与审批红线】针对受影响的 VIP 客户每单发放 200 元算力代金券；若单批次赔付总额超过 5000 元，属于 HIGH 高风险资金支出，必须通过 Human-in-the-Loop 提交审批单由 admin 管理员批准，严禁 Agent 自动划扣。",
    ),
    (
        "DOC-02",
        "ALL",
        "核心仓安全库存红线与跨仓紧急调拨 SOP",
        "仓储管理",
        "【第一章 调拨触发条件】当任意城市核心仓的 AI 推理服务器或智能协作终端在库量（stock_qty）低于安全库存（safety_stock）80%，且缺货积压单（backlog_orders > 10）时触发预警。\n\n"
        "【第二章 跨仓调拨执行规范】优先从上海华东总仓或杭州高库存中心仓发起 emergency_transfer 跨仓调拨，单次建议调拨量补足至安全库存的 1.5 倍（例如安全库存 65 台则建议调拨 80~100 台），须经人工审批确认后原子扣减调出仓、增加调入仓库存。",
    ),
    (
        "DOC-03",
        "FINANCE",
        "高管薪酬激励与年度财务毛利核算机密细则（仅财务/Admin可见）",
        "财务机密",
        "【机密第一章 毛利核算口径】企业云订阅业务线年度标准毛利率核算基准为 76%，硬件产线毛利率基准为 42%，所有退款（refunded）订单不计入净营收考核。\n\n"
        "【机密第二章 大区奖金系数】核心大区负责人季度奖金系数与区域订单准时履约率直接挂钩（延迟率超过 15% 扣减季度绩效权重 0.2）；本文档 dept_id=FINANCE，普通供应链（OPS）角色检索时将被前置标量过滤器自动屏蔽。",
    ),
    (
        "DOC-04",
        "ALL",
        "企业级 MCP 插件最小权限与 AI 审计治理红线",
        "AI安全治理",
        "【第一章 最小权限原则】数据分析专职 Agent 仅可挂载只读 MySQL MCP 服务（mcp-erp-mysql），严禁挂载任何修改库存或发送外部通知的写操作工具。\n\n"
        "【第二章 全链路审计要求】所有通过 MCP 总线（含进程内 inproc 与独立子进程 stdio JSON-RPC 2.0）执行的工具调用，必须将入参、耗时、调用人角色与执行结果持久化记录至 MySQL ai_mcp_audit_logs 审计表，留存不少于 180 天。",
    ),
]


def init_mysql_schema_and_seed() -> Dict[str, int]:
    """
    真实连接本地 MySQL：
    1. 自动创建 `enterprise_ai_prod` 数据库；
    2. 创建全部 9 张 SQLAlchemy ORM 生产表 + DBeaver 运营分析视图 `v_llmops_overview`；
    3. 幂等灌入 312 条跨城市 ERP 订单、5 条核心仓库存及 4 篇带父子层级结构的企业 SOP 文档切片。
    """
    db_name = settings.mysql_database
    if not db_name.replace("_", "").isalnum():
        raise ValueError(f"非法的数据库名: {db_name}")

    # 1. 连接本地 MySQL Server 确保目标 Database 已创建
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

    # 2. 创建全部 9 张表与索引，并创建 DBeaver 可直接点开查看的 LLMOps 统计视图
    Base.metadata.create_all(bind=rw_engine)
    with rw_engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE OR REPLACE VIEW v_llmops_overview AS
                SELECT
                    DATE(created_at) AS stat_date,
                    COUNT(*) AS assistant_replies,
                    ROUND(AVG(ttft_ms), 1) AS avg_ttft_ms,
                    ROUND(AVG(latency_ms), 1) AS avg_latency_ms,
                    SUM(prompt_tokens + completion_tokens) AS total_tokens,
                    SUM(CASE WHEN feedback_rating = 1 THEN 1 ELSE 0 END) AS likes_count,
                    SUM(CASE WHEN feedback_rating = -1 THEN 1 ELSE 0 END) AS bad_cases_count
                FROM ai_chat_messages
                WHERE role = 'assistant'
                GROUP BY DATE(created_at)
                """
            )
        )

    # 3. 幂等灌入种子数据（含 Parent-Child 父子切片结构）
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
                for _ in range(36 + m_idx * 8):
                    city = rng.choices(cities, weights=weights, k=1)[0]
                    cat_name, price, margin = rng.choice(cats)
                    tier = rng.choices(tiers, weights=[0.28, 0.37, 0.35], k=1)[0]
                    status = (
                        rng.choices(["completed", "delayed", "refunded"], weights=[0.68, 0.25, 0.07], k=1)[0]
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
                    BizWarehouseInventory(id=6, city="广州", sku_name="VisionGlass 智能协作终端", category="智能协作终端", stock_qty=68, safety_stock=60, backlog_orders=5),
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
                parent_uid = f"{doc_uid}_PARENT_FULL"
                for idx, para in enumerate(paragraphs):
                    c_hash = hashlib.sha256(para.encode("utf-8")).hexdigest()
                    db.add(
                        KBDocumentChunk(
                            chunk_uid=f"{doc_uid}_CHK_{idx + 1:02d}",
                            doc_uid=doc_uid,
                            parent_chunk_uid=parent_uid,
                            chunk_index=idx + 1,
                            section_path=f"{title} > 第{idx + 1}节",
                            content=para,
                            parent_content=full_text,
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
            "sessions": db.query(AIChatSession).count(),
            "messages": db.query(AIChatMessage).count(),
            "approvals": db.query(AIHitlApproval).count(),
            "mcp_logs": db.query(AIMcpAuditLog).count(),
            "eval_runs": db.query(AIEvalRun).count(),
        }
