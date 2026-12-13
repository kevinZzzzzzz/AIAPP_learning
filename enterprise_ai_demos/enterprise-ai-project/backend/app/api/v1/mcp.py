"""
MCP 插件总线管理、在线沙盒调试、Resource 读取与 MySQL 调用审计流水控制器
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import CurrentUser, get_current_user, require_admin
from app.db.models import AIMcpAuditLog
from app.db.mysql import SessionLocal
from app.schemas.chat import McpDebugCallRequest, McpReadResourceRequest, McpToggleRequest
from app.tools.mcp_hub import ToolContext
from app.tools.registry import mcp_hub

router = APIRouter(prefix="/mcp", tags=["MCP Plugin Bus & Audit"])


def get_recent_mcp_logs(limit: int = 20) -> list[Dict[str, Any]]:
    with SessionLocal() as db:
        rows = db.query(AIMcpAuditLog).order_by(AIMcpAuditLog.id.desc()).limit(limit).all()
        return [
            {
                "id": r.id,
                "trace_id": r.trace_id,
                "server_id": r.server_id,
                "transport": r.transport,
                "tool_name": r.tool_name,
                "caller_agent": r.caller_agent,
                "user_role": r.user_role,
                "arguments_json": r.arguments_json or {},
                "result_preview": r.result_preview or "",
                "is_success": r.is_success,
                "cost_ms": r.cost_ms,
                "created_at": r.created_at.strftime("%H:%M:%S") if r.created_at else "",
            }
            for r in rows
        ]


@router.get("/servers")
async def list_mcp_servers(_: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    return {
        "servers": await mcp_hub.describe_all_servers(),
        "audit_logs": get_recent_mcp_logs(20),
    }


@router.post("/toggle")
async def toggle_mcp_server(
    req: McpToggleRequest, _: CurrentUser = Depends(require_admin)
) -> Dict[str, Any]:
    ok = mcp_hub.set_server_enabled(req.server_id, req.enabled)
    if not ok:
        raise HTTPException(status_code=404, detail=f"未找到 MCP Server: {req.server_id}")
    return {
        "ok": True,
        "server_id": req.server_id,
        "enabled": req.enabled,
        "servers": await mcp_hub.describe_all_servers(),
    }


@router.post("/test_tool")
async def debug_call_mcp_tool(
    req: McpDebugCallRequest, user: CurrentUser = Depends(get_current_user)
) -> Dict[str, Any]:
    """在线单步调试任意 MCP 工具（真实通过 inproc 或 stdio JSON-RPC 调用并落库 MySQL 审计表）"""
    ctx = ToolContext(user=user, session_uid="mcp_sandbox", caller_agent="mcp_debug_console")
    res = await mcp_hub.call_tool(req.tool_name, req.arguments, ctx)
    return {
        "result": res,
        "audit_logs": get_recent_mcp_logs(20),
    }


@router.post("/read_resource")
async def read_mcp_resource(
    req: McpReadResourceRequest, _: CurrentUser = Depends(get_current_user)
) -> Dict[str, Any]:
    srv = mcp_hub.servers.get(req.server_id)
    if not srv:
        raise HTTPException(status_code=404, detail=f"未找到 MCP Server: {req.server_id}")
    data = await srv.read_resource(req.uri)
    return {"ok": True, "server_id": req.server_id, "uri": req.uri, "data": data}
