"""001_init_enterprise_tables: 完整创建企业级 AI 平台 9 张核心 MySQL 表与联合索引

支持在 backend 目录下直接执行标准 Alembic 迁移命令：
  alembic upgrade head
  alembic downgrade base
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_chat_sessions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False, comment="自增物理主键"),
        sa.Column("session_uid", sa.String(64), nullable=False, comment="对外会话唯一ID"),
        sa.Column("tenant_id", sa.String(64), nullable=False, server_default="default", comment="多租户隔离ID"),
        sa.Column("user_id", sa.String(64), nullable=False, comment="归属用户ID"),
        sa.Column("title", sa.String(200), nullable=False, server_default="新对话", comment="会话自动标题"),
        sa.Column("rolling_summary", sa.Text(), nullable=True, comment="历史长对话滚动压缩摘要"),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("0"), comment="软删除标记"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_uid"),
        comment="AI多轮会话主表",
    )
    op.create_index(
        "idx_tenant_user_updated", "ai_chat_sessions", ["tenant_id", "user_id", "is_deleted", "updated_at"]
    )

    op.create_table(
        "ai_chat_messages",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("message_uid", sa.String(64), nullable=False, comment="对外消息唯一ID"),
        sa.Column("session_uid", sa.String(64), nullable=False, comment="关联会话ID"),
        sa.Column("trace_id", sa.String(64), nullable=True, comment="链路追踪TraceID"),
        sa.Column("role", sa.String(20), nullable=False, comment="角色 user/assistant"),
        sa.Column("content", sa.Text(), nullable=False, comment="Markdown消息正文"),
        sa.Column("tool_calls", sa.JSON(), nullable=True, comment="MCP工具调用耗时与入参轨迹JSON"),
        sa.Column("citations", sa.JSON(), nullable=True, comment="RAG命中的文档切片引用JSON"),
        sa.Column("ui_payload", sa.JSON(), nullable=True, comment="Generative UI图表或审批快照JSON"),
        sa.Column("model_name", sa.String(64), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ttft_ms", sa.Integer(), nullable=False, server_default="0", comment="首字响应延迟(毫秒)"),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0", comment="总耗时(毫秒)"),
        sa.Column("feedback_rating", sa.Integer(), nullable=False, server_default="0", comment="1点赞/-1点踩/0未评"),
        sa.Column("feedback_comment", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("message_uid"),
        comment="AI对话消息明细、UI快照与点赞点踩反馈表",
    )
    op.create_index("idx_session_id_order", "ai_chat_messages", ["session_uid", "id"])
    op.create_index("idx_feedback_created", "ai_chat_messages", ["feedback_rating", "created_at"])

    op.create_table(
        "kb_documents",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("doc_uid", sa.String(64), nullable=False),
        sa.Column("tenant_id", sa.String(64), nullable=False, server_default="default"),
        sa.Column("dept_id", sa.String(64), nullable=False, server_default="ALL", comment="可见部门权限"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("file_sha256", sa.String(64), nullable=False),
        sa.Column("parse_status", sa.String(20), nullable=False, server_default="INDEXED"),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding_model", sa.String(64), nullable=False, server_default="hybrid-bm25-bigram-v2"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("doc_uid"),
        comment="RAG知识库原始文档生命周期与部门权限表",
    )
    op.create_index("idx_kb_dept_status", "kb_documents", ["tenant_id", "dept_id", "parse_status"])

    op.create_table(
        "kb_document_chunks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("chunk_uid", sa.String(64), nullable=False, comment="切片唯一ID(对应向量库PK)"),
        sa.Column("doc_uid", sa.String(64), nullable=False),
        sa.Column("parent_chunk_uid", sa.String(64), nullable=True, comment="父章节ID"),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("section_path", sa.String(255), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("parent_content", sa.Text(), nullable=True),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("chunk_uid"),
        comment="RAG文档切片原文与父子层级表",
    )
    op.create_index("idx_doc_seq", "kb_document_chunks", ["doc_uid", "chunk_index"])
    op.create_index("idx_parent_chunk_uid", "kb_document_chunks", ["parent_chunk_uid"])

    op.create_table(
        "ai_hitl_approvals",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("approval_uid", sa.String(64), nullable=False),
        sa.Column("session_uid", sa.String(64), nullable=True),
        sa.Column("action_type", sa.String(64), nullable=False),
        sa.Column("target", sa.String(255), nullable=False),
        sa.Column("amount_or_qty", sa.Float(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(16), nullable=False, server_default="HIGH"),
        sa.Column("status", sa.String(16), nullable=False, server_default="PENDING"),
        sa.Column("reviewer_id", sa.String(64), nullable=True),
        sa.Column("effect_log", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("approval_uid"),
        comment="Human-in-the-Loop高危动作人工审批单表",
    )
    op.create_index("idx_hitl_status_created", "ai_hitl_approvals", ["status", "created_at"])

    op.create_table(
        "ai_mcp_audit_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("trace_id", sa.String(64), nullable=False),
        sa.Column("server_id", sa.String(64), nullable=False),
        sa.Column("transport", sa.String(32), nullable=False),
        sa.Column("tool_name", sa.String(64), nullable=False),
        sa.Column("caller_agent", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("user_role", sa.String(32), nullable=False),
        sa.Column("arguments_json", sa.JSON(), nullable=True),
        sa.Column("result_preview", sa.String(500), nullable=True),
        sa.Column("is_success", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("cost_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        comment="MCP插件总线工具调用审计流水表",
    )
    op.create_index("idx_mcp_server_created", "ai_mcp_audit_logs", ["server_id", "created_at"])
    op.create_index("idx_mcp_trace", "ai_mcp_audit_logs", ["trace_id"])

    op.create_table(
        "ai_eval_runs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("run_uid", sa.String(64), nullable=False),
        sa.Column("triggered_by", sa.String(64), nullable=False),
        sa.Column("total_cases", sa.Integer(), nullable=False),
        sa.Column("passed_cases", sa.Integer(), nullable=False),
        sa.Column("pass_rate", sa.Float(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("case_details", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_uid"),
        comment="LLMOps自动化基准评测集运行报告表",
    )

    op.create_table(
        "biz_regional_orders",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("order_month", sa.String(16), nullable=False),
        sa.Column("city", sa.String(32), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("customer_tier", sa.String(32), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("revenue", sa.Float(), nullable=False),
        sa.Column("profit", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        comment="ERP区域经营订单业务表",
    )
    op.create_index("idx_biz_order_city_status", "biz_regional_orders", ["city", "status"])
    op.create_index("idx_biz_order_month", "biz_regional_orders", ["order_month"])

    op.create_table(
        "biz_warehouse_inventory",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("city", sa.String(32), nullable=False),
        sa.Column("sku_name", sa.String(128), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("stock_qty", sa.Integer(), nullable=False),
        sa.Column("safety_stock", sa.Integer(), nullable=False),
        sa.Column("backlog_orders", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        comment="ERP区域核心仓储实时库存表",
    )


def downgrade() -> None:
    for tbl in (
        "biz_warehouse_inventory",
        "biz_regional_orders",
        "ai_eval_runs",
        "ai_mcp_audit_logs",
        "ai_hitl_approvals",
        "kb_document_chunks",
        "kb_documents",
        "ai_chat_messages",
        "ai_chat_sessions",
    ):
        op.drop_table(tbl)
