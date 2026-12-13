"""
挂载企业三大专职 MCP Servers 至统一 `mcp_hub` 总线
===================================================
1. `mcp-erp-mysql`     (inproc-jsonrpc)   -> 授权给 `data_analyst`
2. `mcp-knowledge-rag` (inproc-jsonrpc)   -> 授权给 `knowledge_rag`
3. `mcp-ops-stdio`     (stdio-subprocess) -> 授权给 `ops_executor`（真实拉起独立 Python 子进程 JSON-RPC 2.0 通信）
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from app.agents.guardrails import validate_readonly_mysql
from app.db.models import KBDocument, KBDocumentChunk
from app.db.mysql import SessionLocal, execute_readonly_sql, inspect_business_tables_ddl
from app.services.rag_service import rag_service
from app.tools.mcp_hub import (
    EnterpriseMCPHub,
    InProcessMCPServer,
    StdioMCPClientConnection,
    ToolContext,
)

STDIO_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "mcp_servers" / "ops_stdio_server.py"


def build_default_mcp_hub() -> EnterpriseMCPHub:
    hub = EnterpriseMCPHub()

    # ======================== MCP Server 1: ERP MySQL 只读数据服务 ========================
    erp_srv = InProcessMCPServer(
        server_id="mcp-erp-mysql",
        title="ERP 经营与仓储只读数据服务 (MySQL)",
        description="直连本地 MySQL `enterprise_ai_prod`，在 READ ONLY 只读事务隔离下提供表结构探查、SQL 查询与区域异常 KPI 诊断",
        scope="data_analyst",
    )
    erp_srv.add_static_resource(
        "mcp://erp/allowed-tables",
        "允许 AI 只读访问的 MySQL 业务表白名单",
        "biz_regional_orders 与 biz_warehouse_inventory",
    )

    @erp_srv.tool(
        name="inspect_erp_schema",
        description="查看本地 MySQL 中 `biz_regional_orders` 与 `biz_warehouse_inventory` 的 SHOW CREATE TABLE DDL 与采样数据。",
        parameters={"type": "object", "properties": {}},
    )
    def inspect_erp_schema(_: Dict[str, Any], __: ToolContext) -> Dict[str, Any]:
        return {"ok": True, "schema": inspect_business_tables_ddl()}

    @erp_srv.tool(
        name="query_erp_sql",
        description="在 MySQL READ ONLY 只读事务下执行 SELECT 查询，并声明前端可视化图表配置（bar/line/donut/table）。",
        parameters={
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "MySQL 语法的只读 SELECT 语句（字符串拼接请使用 CONCAT）"},
                "chart_type": {"type": "string", "enum": ["bar", "line", "donut", "table"], "description": "图表形态"},
                "chart_title": {"type": "string", "description": "图表标题"},
                "x_key": {"type": "string", "description": "横轴字段别名"},
                "y_key": {"type": "string", "description": "纵轴数值字段别名"},
            },
            "required": ["sql", "chart_type", "chart_title", "x_key", "y_key"],
        },
    )
    def query_erp_sql(args: Dict[str, Any], _: ToolContext) -> Dict[str, Any]:
        raw_sql = str(args.get("sql") or "")
        try:
            safe_sql = validate_readonly_mysql(raw_sql)
            cols, rows = execute_readonly_sql(safe_sql, max_rows=40)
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
            return {"ok": False, "sql": raw_sql, "error": str(exc)}

    @erp_srv.tool(
        name="diagnose_city_sla_kpi",
        description="一键在本地 MySQL 中统计指定城市（或全部城市）的订单履约延迟率、退单率与安全库存缺口。",
        parameters={
            "type": "object",
            "properties": {"city": {"type": "string", "description": "可选：城市名（如 深圳），留空统计全国各城市"}},
        },
    )
    def diagnose_city_sla_kpi(args: Dict[str, Any], _: ToolContext) -> Dict[str, Any]:
        city = str(args.get("city") or "").strip().rstrip("市")
        where_clause = f"WHERE city = '{city}'" if city and city.isalnum() else ""
        sql = (
            "SELECT city, COUNT(*) AS total_orders, "
            "SUM(CASE WHEN status='delayed' THEN 1 ELSE 0 END) AS delayed_orders, "
            "ROUND(SUM(CASE WHEN status='delayed' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS delayed_rate_pct, "
            "ROUND(SUM(revenue), 2) AS total_revenue "
            f"FROM biz_regional_orders {where_clause} GROUP BY city ORDER BY delayed_rate_pct DESC"
        )
        _, rows = execute_readonly_sql(sql, max_rows=20)
        return {"ok": True, "kpi_rows": rows}

    # ======================== MCP Server 2: Hybrid RAG 企业知识合规服务 ========================
    rag_srv = InProcessMCPServer(
        server_id="mcp-knowledge-rag",
        title="SOP 合规知识库混合检索服务 (Pre-filtering + 父子索引)",
        description="基于本地 MySQL `kb_documents` 与 `kb_document_chunks`，提供部门权限隔离过滤、BM25+向量 RRF 融合检索与父块全文回表",
        scope="knowledge_rag",
    )
    rag_srv.add_static_resource(
        "mcp://rag/acl-policy",
        "RAG 标量前置权限过滤策略",
        "admin 可检索 ALL/OPS/FINANCE；analyst 仅可检索 ALL 与所属 OPS 部门文档",
    )

    @rag_srv.tool(
        name="search_enterprise_kb",
        description="混合检索企业 SOP 知识库（自动按当前登录用户角色执行部门权限 Pre-filtering 过滤，并附带父章节上下文）。",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "检索问题或关键词"},
                "top_k": {"type": "integer", "description": "返回切片条数（默认 3）"},
            },
            "required": ["query"],
        },
    )
    def search_enterprise_kb(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        q = str(args.get("query") or "")
        top_k = int(args.get("top_k") or 3)
        hits = rag_service.search(q, user=ctx.user, top_k=top_k)
        return {"ok": True, "query": q, "user_role": ctx.user.role, "user_dept": ctx.user.dept_id, "hits": hits}

    @rag_srv.tool(
        name="read_full_sop_document",
        description="根据文档编号（如 DOC-01、DOC-02）回本地 MySQL 读取整篇 SOP 制度完整原文（受 RBAC 部门可见性校验）。",
        parameters={
            "type": "object",
            "properties": {"doc_uid": {"type": "string", "description": "文档唯一编号，如 DOC-01"}},
            "required": ["doc_uid"],
        },
    )
    def read_full_sop_document(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        doc_uid = str(args.get("doc_uid") or "").strip().upper()
        with SessionLocal() as db:
            doc = db.query(KBDocument).filter(KBDocument.doc_uid == doc_uid).first()
            if not doc:
                return {"ok": False, "error": f"未找到制度文档: {doc_uid}"}
            if ctx.user.role != "admin" and doc.dept_id not in ("ALL", ctx.user.dept_id):
                return {
                    "ok": False,
                    "error": f"权限拒绝：当前角色 `{ctx.user.role}` ({ctx.user.dept_id}) 无权调阅 `{doc.dept_id}` 部门机密文档 {doc_uid}",
                }
            chunks = (
                db.query(KBDocumentChunk)
                .filter(KBDocumentChunk.doc_uid == doc_uid, KBDocumentChunk.is_active.is_(True))
                .order_by(KBDocumentChunk.chunk_index.asc())
                .all()
            )
            return {
                "ok": True,
                "doc_uid": doc.doc_uid,
                "title": doc.title,
                "dept_id": doc.dept_id,
                "full_content": "\n\n".join([c.content for c in chunks]),
            }

    # ======================== MCP Server 3: 真实 stdio 子进程供应链执行与 HITL 服务 ========================
    ops_stdio_srv = StdioMCPClientConnection(
        server_id="mcp-ops-stdio",
        title="供应链天气、飞书告警与 HITL 审批服务 (stdio 独立子进程)",
        description="独立 Python 子进程通过标准 stdin/stdout JSON-RPC 2.0 通信：查实时天气、推送告警群卡片、向本地 MySQL 写入 PENDING 审批单",
        scope="ops_executor",
        script_path=STDIO_SCRIPT_PATH,
    )

    hub.register_server(erp_srv)
    hub.register_server(rag_srv)
    hub.register_server(ops_stdio_srv)
    return hub


mcp_hub = build_default_mcp_hub()
