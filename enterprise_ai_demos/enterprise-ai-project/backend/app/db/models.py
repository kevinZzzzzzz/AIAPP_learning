"""
企业级 AI 应用标准 ORM 数据表定义（SQLAlchemy 2.0，共 9 张生产表，DBeaver 可直连查看全部中文注释）
=====================================================================================================
A. AI 平台核心治理 7 张表：
   1. `ai_chat_sessions`   —— 多轮会话主表（双 ID 设计 + 租户隔离 + 滚动摘要）
   2. `ai_chat_messages`   —— 消息明细表（固化 tool_calls / citations / ui_payload JSON 快照 + 真实 TTFT + 点赞点踩）
   3. `kb_documents`       —— RAG 知识库原始文档与部门可见权限表（file_sha256 防重）
   4. `kb_document_chunks` —— RAG 切片原文与父子层级表（parent_chunk_uid 父子回表 + content_hash 增量省费）
   5. `ai_hitl_approvals`  —— Human-in-the-Loop 高危写操作人工审批流水表
   6. `ai_mcp_audit_logs`  —— MCP 插件总线工具调用审计表（记录 inproc 与 stdio JSON-RPC 每次调用耗时、入参与状态）
   7. `ai_eval_runs`       —— LLMOps 自动化基准评测集（Golden Dataset）运行报告表
B. 企业 ERP 真实业务 2 张表（供 Text-to-SQL 只读分析与 HITL 审批写库事务联动）：
   8. `biz_regional_orders`
   9. `biz_warehouse_inventory`
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class AIChatSession(Base):
    __tablename__ = "ai_chat_sessions"
    __table_args__ = (
        Index("idx_tenant_user_updated", "tenant_id", "user_id", "is_deleted", "updated_at"),
        {"comment": "AI多轮会话主表"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="自增物理主键")
    session_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="对外会话唯一ID")
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", nullable=False, comment="多租户隔离ID")
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="归属用户ID")
    title: Mapped[str] = mapped_column(String(200), default="新对话", nullable=False, comment="会话自动标题")
    rolling_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="历史长对话滚动压缩摘要")
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, comment="软删除标记")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AIChatMessage(Base):
    __tablename__ = "ai_chat_messages"
    __table_args__ = (
        Index("idx_session_id_order", "session_uid", "id"),
        Index("idx_feedback_created", "feedback_rating", "created_at"),
        {"comment": "AI对话消息明细、UI快照与点赞点踩反馈表"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True, comment="自增物理主键")
    message_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="对外消息唯一ID")
    session_uid: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联会话ID")
    trace_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="链路追踪TraceID")
    role: Mapped[str] = mapped_column(String(20), nullable=False, comment="角色 user/assistant")
    content: Mapped[str] = mapped_column(Text, default="", nullable=False, comment="Markdown消息正文")
    tool_calls: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSON, nullable=True, comment="MCP工具调用耗时与入参轨迹JSON"
    )
    citations: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSON, nullable=True, comment="RAG命中的文档切片引用JSON"
    )
    ui_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, comment="Generative UI图表或审批卡片快照JSON(用于刷新历史回显)"
    )
    model_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="实际响应模型")
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="输入Token数")
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="输出Token数")
    ttft_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="首字响应延迟(毫秒)")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="总耗时(毫秒)")
    feedback_rating: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False, comment="用户反馈: 1点赞 / -1点踩 / 0未评价"
    )
    feedback_comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True, comment="点踩具体原因")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class KBDocument(Base):
    __tablename__ = "kb_documents"
    __table_args__ = (
        Index("idx_kb_dept_status", "tenant_id", "dept_id", "parse_status"),
        {"comment": "RAG知识库原始文档生命周期与部门权限表"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    doc_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="文档业务唯一编号")
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", nullable=False, comment="租户ID")
    dept_id: Mapped[str] = mapped_column(
        String(64), default="ALL", nullable=False, comment="可见部门权限: ALL全员 / OPS供应链 / FINANCE财务"
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False, comment="制度文档标题")
    category: Mapped[str] = mapped_column(String(64), default="企业规范", nullable=False, comment="分类")
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, comment="文档内容SHA256防重复入库")
    parse_status: Mapped[str] = mapped_column(
        String(20), default="INDEXED", nullable=False, comment="状态: PENDING/INDEXED/ARCHIVED"
    )
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="切分总Chunk数")
    embedding_model: Mapped[str] = mapped_column(String(64), default="hybrid-bm25-bigram-v2", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class KBDocumentChunk(Base):
    __tablename__ = "kb_document_chunks"
    __table_args__ = (
        Index("idx_doc_seq", "doc_uid", "chunk_index"),
        Index("idx_parent_chunk_uid", "parent_chunk_uid"),
        {"comment": "RAG文档切片原文与父子层级表(chunk_uid与向量索引主键1对1映射)"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chunk_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="切片唯一ID(向量库PK)")
    doc_uid: Mapped[str] = mapped_column(String(64), nullable=False, comment="所属文档ID")
    parent_chunk_uid: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, comment="父级完整章节块ID(子句命中后回表拉取完整父块上下文)"
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, comment="段落顺序号")
    section_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, comment="章节标题路径")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="子切片检索原文")
    parent_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True, comment="父章节完整上下文原文")
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="估算Token长度")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, comment="切片SHA256(增量更新免重算向量)")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="软删除生效标记")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class AIHitlApproval(Base):
    __tablename__ = "ai_hitl_approvals"
    __table_args__ = (
        Index("idx_hitl_status_created", "status", "created_at"),
        {"comment": "Human-in-the-Loop高危动作人工审批单表"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    approval_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="对外审批单号")
    session_uid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="触发会话ID")
    action_type: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="动作类型 emergency_transfer/compensation_voucher/p0_work_order"
    )
    target: Mapped[str] = mapped_column(String(255), nullable=False, comment="作用目标仓库或客户群")
    amount_or_qty: Mapped[float] = mapped_column(Float, nullable=False, comment="涉及金额(元)或调拨台数")
    reason: Mapped[str] = mapped_column(Text, nullable=False, comment="申请理由与SOP合规条款依据")
    risk_level: Mapped[str] = mapped_column(String(16), default="HIGH", nullable=False, comment="HIGH / MEDIUM")
    status: Mapped[str] = mapped_column(String(16), default="PENDING", nullable=False, comment="PENDING/APPROVED/REJECTED")
    reviewer_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, comment="审批管理员ID")
    effect_log: Mapped[Optional[str]] = mapped_column(String(500), nullable=True, comment="审批落地执行回执")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AIMcpAuditLog(Base):
    __tablename__ = "ai_mcp_audit_logs"
    __table_args__ = (
        Index("idx_mcp_server_created", "server_id", "created_at"),
        Index("idx_mcp_trace", "trace_id"),
        {"comment": "MCP插件总线工具调用审计流水表(含inproc与stdio子进程JSON-RPC记录)"},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="关联请求TraceID")
    server_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="MCP服务ID (如 mcp-ops-stdio)")
    transport: Mapped[str] = mapped_column(String(32), nullable=False, comment="传输层 inproc-jsonrpc / stdio-subprocess")
    tool_name: Mapped[str] = mapped_column(String(64), nullable=False, comment="调用的MCP工具名称")
    caller_agent: Mapped[str] = mapped_column(String(64), nullable=False, comment="发起调用的专职Agent或调试台")
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="当前登录用户ID")
    user_role: Mapped[str] = mapped_column(String(32), nullable=False, comment="用户角色 admin/analyst")
    arguments_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True, comment="调用入参JSON")
    result_preview: Mapped[Optional[str]] = mapped_column(String(500), nullable=True, comment="响应摘要预览")
    is_success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, comment="是否执行成功")
    cost_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False, comment="RPC端到端耗时(毫秒)")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


class AIEvalRun(Base):
    __tablename__ = "ai_eval_runs"
    __table_args__ = ({"comment": "LLMOps自动化基准评测集(Golden Dataset)运行报告表"},)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_uid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, comment="评测批次唯一编号")
    triggered_by: Mapped[str] = mapped_column(String(64), nullable=False, comment="触发人ID")
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, comment="评测用例总数")
    passed_cases: Mapped[int] = mapped_column(Integer, nullable=False, comment="通过用例数")
    pass_rate: Mapped[float] = mapped_column(Float, nullable=False, comment="总通过率(%)")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, comment="评测总耗时(毫秒)")
    case_details: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSON, nullable=True, comment="逐条评测用例结果明细JSON"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), nullable=False)


# ======================== 企业 ERP 真实业务表 ========================

class BizRegionalOrder(Base):
    __tablename__ = "biz_regional_orders"
    __table_args__ = (
        Index("idx_biz_order_city_status", "city", "status"),
        Index("idx_biz_order_month", "order_month"),
        {"comment": "ERP区域经营订单业务表"},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_month: Mapped[str] = mapped_column(String(16), nullable=False, comment="订单月份 YYYY-MM")
    city: Mapped[str] = mapped_column(String(32), nullable=False, comment="城市")
    category: Mapped[str] = mapped_column(String(64), nullable=False, comment="产品线")
    customer_tier: Mapped[str] = mapped_column(String(32), nullable=False, comment="客户等级 VIP/Enterprise/Standard")
    status: Mapped[str] = mapped_column(String(32), nullable=False, comment="状态 completed/delayed/refunded")
    revenue: Mapped[float] = mapped_column(Float, nullable=False, comment="订单营收(元)")
    profit: Mapped[float] = mapped_column(Float, nullable=False, comment="订单毛利(元)")


class BizWarehouseInventory(Base):
    __tablename__ = "biz_warehouse_inventory"
    __table_args__ = ({"comment": "ERP区域核心仓储实时库存表"},)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    city: Mapped[str] = mapped_column(String(32), nullable=False, comment="仓库所在城市")
    sku_name: Mapped[str] = mapped_column(String(128), nullable=False, comment="SKU商品名称")
    category: Mapped[str] = mapped_column(String(64), nullable=False, comment="商品分类")
    stock_qty: Mapped[int] = mapped_column(Integer, nullable=False, comment="当前在库数量(台)")
    safety_stock: Mapped[int] = mapped_column(Integer, nullable=False, comment="安全库存红线(台)")
    backlog_orders: Mapped[int] = mapped_column(Integer, nullable=False, comment="积压缺货订单数")
