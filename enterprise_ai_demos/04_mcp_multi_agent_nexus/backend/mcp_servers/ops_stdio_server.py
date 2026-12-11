"""
真实 stdio 子进程 MCP Server（遵循 Model Context Protocol JSON-RPC 2.0 标准通信格式）
====================================================================================
通过标准输入/输出（stdin/stdout 按行 JSON-RPC 2.0 帧）向宿主 MCPHub 暴露外部运维与供应链工具：
- initialize  : 返回协议版本与 Server 能力声明
- tools/list  : 返回该 MCP Server 注册的全部工具 JSON Schema
- tools/call  : 动态查表分发执行对应工具（零 if/elif 硬编码分支）
"""
from __future__ import annotations

import json
import sqlite3
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List

DB_PATH = Path(__file__).resolve().parent.parent / "nexus_enterprise.db"


class StdioMCPServer:
    """基于装饰器注册表模式的轻量级标准 JSON-RPC 2.0 stdio MCP Server"""

    def __init__(self, name: str, version: str = "1.0.0"):
        self.name = name
        self.version = version
        self._schemas: Dict[str, Dict[str, Any]] = {}
        self._handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}

    def tool(self, name: str, description: str, parameters: Dict[str, Any]):
        """装饰器：将函数自动登记到 MCP 工具字典，彻底告别 if/elif"""
        def decorator(fn: Callable[[Dict[str, Any]], Dict[str, Any]]):
            self._schemas[name] = {
                "name": name,
                "description": description,
                "inputSchema": parameters,
            }
            self._handlers[name] = fn
            return fn
        return decorator

    def handle_rpc(self, req: Dict[str, Any]) -> Dict[str, Any]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {"name": self.name, "version": self.version},
                    "capabilities": {"tools": {}},
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": list(self._schemas.values())},
            }

        if method == "tools/call":
            tool_name = params.get("name", "")
            arguments = params.get("arguments") or {}
            handler = self._handlers.get(tool_name)
            if not handler:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"未找到 MCP 工具: {tool_name}"},
                }
            try:
                data = handler(arguments)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                        "structuredContent": data,
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"工具执行异常: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"不支持的 JSON-RPC 方法: {method}"},
        }


server = StdioMCPServer("mcp-ops-stdio", version="1.2.0")

CITY_LOGISTICS_STATE = {
    "上海": {"weather": "多云 18°C", "hub_status": "正常", "delay_hours": 0, "carrier_load": "72%"},
    "北京": {"weather": "大风降温 7°C", "hub_status": "干线轻度拥堵", "delay_hours": 4, "carrier_load": "84%"},
    "深圳": {"weather": "雷阵雨 24°C", "hub_status": "华南仓暴雨预警（部分冷链/精密硬件延误）", "delay_hours": 14, "carrier_load": "95%"},
    "杭州": {"weather": "小雨 16°C", "hub_status": "正常", "delay_hours": 1, "carrier_load": "69%"},
    "广州": {"weather": "阵雨 25°C", "hub_status": "干线缓行", "delay_hours": 6, "carrier_load": "88%"},
    "成都": {"weather": "阴 15°C", "hub_status": "正常", "delay_hours": 0, "carrier_load": "64%"},
}


@server.tool(
    name="check_city_logistics_weather",
    description="查询指定城市实时天气、仓储分拨中心状态与预计物流延误时长（小时）。分析履约异常或区域经营风险时调用。",
    parameters={
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "城市名称，如：深圳、上海、北京、广州"},
        },
        "required": ["city"],
    },
)
def check_city_logistics_weather(args: Dict[str, Any]) -> Dict[str, Any]:
    raw_city = str(args.get("city") or "深圳").strip().rstrip("市")
    info = CITY_LOGISTICS_STATE.get(
        raw_city,
        {"weather": "晴间多云 20°C", "hub_status": "正常", "delay_hours": 0, "carrier_load": "65%"},
    )
    return {
        "city": raw_city,
        **info,
        "sla_risk": "HIGH" if info["delay_hours"] >= 12 else ("MEDIUM" if info["delay_hours"] >= 4 else "LOW"),
        "transport": "stdio-jsonrpc-2.0",
    }


@server.tool(
    name="propose_ops_action",
    description="发起企业高风险运营动作提案（如：客户赔付代金券、紧急跨仓调拨、P0级客诉升级工单）。遵循 Human-in-the-Loop 规范，生成待人工审批单，严禁未经审批直接扣款或改库存。",
    parameters={
        "type": "object",
        "properties": {
            "action_type": {
                "type": "string",
                "enum": ["compensation_voucher", "emergency_transfer", "p0_incident_ticket"],
                "description": "动作类型：compensation_voucher(客户赔付券) / emergency_transfer(跨仓紧急调拨) / p0_incident_ticket(P0事故工单)",
            },
            "target": {"type": "string", "description": "作用目标（如：深圳华南仓 / VIP客户群 / 订单号）"},
            "amount_or_qty": {"type": "number", "description": "涉及金额（元）或调拨数量（台）"},
            "reason": {"type": "string", "description": "触发该动作的业务依据与 SOP 条款说明"},
            "risk_level": {
                "type": "string",
                "enum": ["MEDIUM", "HIGH"],
                "description": "风险等级：涉及资金赔付或跨仓调拨通常为 HIGH",
            },
        },
        "required": ["action_type", "target", "amount_or_qty", "reason", "risk_level"],
    },
)
def propose_ops_action(args: Dict[str, Any]) -> Dict[str, Any]:
    action_id = f"ACT-{datetime.now().strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    action_type = str(args.get("action_type") or "p0_incident_ticket")
    target = str(args.get("target") or "深圳区域VIP订单")
    amount_or_qty = float(args.get("amount_or_qty") or 500)
    reason = str(args.get("reason") or "触发履约 SLA 超时保障机制")
    risk_level = str(args.get("risk_level") or "HIGH")
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    conn = sqlite3.connect(str(DB_PATH))
    try:
        conn.execute(
            """
            INSERT INTO hitl_approvals (id, action_type, target, amount_or_qty, reason, risk_level, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'PENDING', ?)
            """,
            (action_id, action_type, target, amount_or_qty, reason, risk_level, created_at),
        )
        conn.commit()
    finally:
        conn.close()

    return {
        "action_id": action_id,
        "action_type": action_type,
        "target": target,
        "amount_or_qty": amount_or_qty,
        "reason": reason,
        "risk_level": risk_level,
        "status": "PENDING",
        "created_at": created_at,
        "hitl_notice": "已创建待人工审批提案（PENDING），需管理员在前端点击【批准执行】后正式生效。",
    }


def main() -> None:
    # 强制 UTF-8 标准输入输出，兼容 Windows PowerShell / GBK 默认控制台编码
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = server.handle_rpc(req)
        except Exception as exc:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"JSON 解析错误: {exc}"},
            }
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()

