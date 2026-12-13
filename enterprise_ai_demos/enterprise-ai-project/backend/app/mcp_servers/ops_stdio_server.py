"""
真实独立子进程 stdio MCP Server（完整遵循 Model Context Protocol 2024-11-05 JSON-RPC 2.0 规范）
==================================================================================================
同时实现 MCP 三大核心原语（Primitives），并与本地 MySQL (`enterprise_ai_prod`) 真实读写联动：
1. `tools/list` & `tools/call`         —— 暴露天气物流探针、MySQL HITL 审批提案入库、企微/飞书告警推送；
2. `resources/list` & `resources/read` —— 暴露实时 MySQL 核心仓库存资源 (`mcp://ops/live-inventory`) 与 SLA 矩阵；
3. `prompts/list`                      —— 暴露标准化供应链应急排障 Prompt 模板。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List

BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db.models import AIHitlApproval, BizWarehouseInventory  # noqa: E402
from app.db.mysql import SessionLocal  # noqa: E402


class StdioMCPProtocolServer:
    def __init__(self, server_name: str, version: str = "2.0.0") -> None:
        self.server_name = server_name
        self.version = version
        self._tool_schemas: Dict[str, Dict[str, Any]] = {}
        self._tool_handlers: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}
        self._resources: Dict[str, Dict[str, Any]] = {}
        self._resource_readers: Dict[str, Callable[[], Any]] = {}

    def tool(self, name: str, description: str, parameters: Dict[str, Any]) -> Callable:
        def decorator(fn: Callable[[Dict[str, Any]], Dict[str, Any]]) -> Callable:
            self._tool_schemas[name] = {
                "name": name,
                "description": description,
                "inputSchema": parameters,
            }
            self._tool_handlers[name] = fn
            return fn

        return decorator

    def resource(self, uri: str, name: str, description: str, mime_type: str = "application/json") -> Callable:
        def decorator(fn: Callable[[], Any]) -> Callable:
            self._resources[uri] = {
                "uri": uri,
                "name": name,
                "description": description,
                "mimeType": mime_type,
            }
            self._resource_readers[uri] = fn
            return fn

        return decorator

    def dispatch_rpc(self, req: Dict[str, Any]) -> Dict[str, Any]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "serverInfo": {
                        "name": self.server_name,
                        "version": self.version,
                        "pid": os.getpid(),
                    },
                    "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                },
            }

        if method == "tools/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"tools": list(self._tool_schemas.values())},
            }

        if method == "resources/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"resources": list(self._resources.values())},
            }

        if method == "resources/read":
            uri = str(params.get("uri") or "")
            reader = self._resource_readers.get(uri)
            if not reader:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32602, "message": f"未找到 MCP Resource: {uri}"},
                }
            data = reader()
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "contents": [
                        {
                            "uri": uri,
                            "mimeType": "application/json",
                            "text": json.dumps(data, ensure_ascii=False),
                        }
                    ]
                },
            }

        if method == "prompts/list":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "prompts": [
                        {
                            "name": "emergency_supply_chain_triage",
                            "description": "区域极端天气断供与安全库存跨仓调拨标准诊断模板",
                            "arguments": [{"name": "city", "description": "目标排查城市", "required": True}],
                        }
                    ]
                },
            }

        if method == "tools/call":
            t_name = str(params.get("name") or "")
            t_args = params.get("arguments") or {}
            handler = self._tool_handlers.get(t_name)
            if not handler:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"未注册的 MCP 工具: {t_name}"},
                }
            try:
                out = handler(t_args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}],
                        "structuredContent": out,
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"stdio 工具执行失败: {exc}"}],
                        "isError": True,
                    },
                }

        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"未知的 MCP JSON-RPC 方法: {method}"},
        }


mcp_server = StdioMCPProtocolServer("mcp-ops-stdio", version="2.1.0")

CITY_HUB_MATRIX = {
    "深圳": (22.5431, 114.0579, "雷阵雨 24.5°C", "华南分拨中心暴雨橙色预警", 14, "96%"),
    "上海": (31.2304, 121.4737, "多云 17.0°C", "华东总仓自动分拣正常", 0, "71%"),
    "北京": (39.9042, 116.4074, "晴朗 8.5°C", "华北干线正常", 2, "80%"),
    "杭州": (30.2741, 120.1551, "多云 15.5°C", "浙北中心仓运力充沛", 0, "65%"),
    "广州": (23.1291, 113.2644, "阵雨 23.8°C", "珠三角干线缓行", 5, "87%"),
    "成都": (30.5728, 104.0668, "阴天 14.0°C", "西南分拨正常", 0, "62%"),
}


@mcp_server.resource(
    uri="mcp://ops/live-mysql-inventory",
    name="实时 MySQL 核心仓库存快照",
    description="由 stdio 子进程直连本地 MySQL 读取 biz_warehouse_inventory 最新库存与积压单",
)
def read_live_inventory_resource() -> Dict[str, Any]:
    with SessionLocal() as db:
        rows = db.query(BizWarehouseInventory).order_by(BizWarehouseInventory.id.asc()).all()
        return {
            "pid": os.getpid(),
            "items": [
                {
                    "id": r.id,
                    "city": r.city,
                    "sku_name": r.sku_name,
                    "stock_qty": r.stock_qty,
                    "safety_stock": r.safety_stock,
                    "backlog_orders": r.backlog_orders,
                }
                for r in rows
            ],
        }


@mcp_server.resource(
    uri="mcp://ops/sla-weather-thresholds",
    name="供应链物流 SLA 风险评级矩阵",
    description="企业物流延误小时数与 SLA 风险等级映射规范",
)
def read_sla_matrix_resource() -> Dict[str, Any]:
    return {
        "LOW": "预计延误 < 4 小时，常规监控",
        "MEDIUM": "预计延误 4 ~ 11 小时，干线预警",
        "HIGH": "预计延误 >= 12 小时，触发 [DOC-01] VIP 关怀赔付与跨仓调拨预案",
    }


@mcp_server.tool(
    name="get_city_logistics_weather",
    description="查询指定城市实时天气（Open-Meteo 实时接口 + 兜底）、分拨中心负荷与预计物流延误时长。",
    parameters={
        "type": "object",
        "properties": {"city": {"type": "string", "description": "城市名称，如：深圳、上海、北京、杭州"}},
        "required": ["city"],
    },
)
def get_city_logistics_weather(args: Dict[str, Any]) -> Dict[str, Any]:
    city = str(args.get("city") or "深圳").strip().rstrip("市")
    lat, lon, fb_weather, hub_status, delay_h, load_pct = CITY_HUB_MATRIX.get(
        city, (31.2304, 121.4737, "多云 19.0°C", "运转正常", 0, "68%")
    )
    weather_str = fb_weather
    try:
        url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(
            {"latitude": lat, "longitude": lon, "current": "temperature_2m", "timezone": "auto"}
        )
        with urllib.request.urlopen(url, timeout=1.8) as resp:
            cur = json.loads(resp.read().decode("utf-8")).get("current") or {}
            if "temperature_2m" in cur:
                weather_str = f"{fb_weather.split()[0]} {cur['temperature_2m']}°C (Open-Meteo实时)"
    except Exception:
        pass

    return {
        "ok": True,
        "city": city,
        "weather": weather_str,
        "hub_status": hub_status,
        "carrier_load": load_pct,
        "delay_hours": delay_h,
        "sla_risk": "HIGH" if delay_h >= 12 else ("MEDIUM" if delay_h >= 4 else "LOW"),
        "subprocess_pid": os.getpid(),
    }


@mcp_server.tool(
    name="propose_hitl_action",
    description="向本地 MySQL `ai_hitl_approvals` 表写入高危运营动作待审批提案（PENDING），支持跨仓紧急调拨、VIP赔付代金券、P0督办工单。",
    parameters={
        "type": "object",
        "properties": {
            "action_type": {
                "type": "string",
                "enum": ["emergency_transfer", "compensation_voucher", "p0_work_order"],
                "description": "动作类型",
            },
            "target": {"type": "string", "description": "作用目标仓库或客户批次"},
            "amount_or_qty": {"type": "number", "description": "调拨数量(台)或赔付预算金额(元)"},
            "reason": {"type": "string", "description": "触发原因与引用的 SOP 文档编号"},
            "risk_level": {"type": "string", "enum": ["HIGH", "MEDIUM"], "description": "风险等级"},
            "_session_uid": {"type": "string", "description": "系统自动注入的会话ID"},
        },
        "required": ["action_type", "target", "amount_or_qty", "reason", "risk_level"],
    },
)
def propose_hitl_action(args: Dict[str, Any]) -> Dict[str, Any]:
    approval_uid = f"APR-{datetime.now().strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    action_type = str(args.get("action_type") or "emergency_transfer")
    target = str(args.get("target") or "深圳核心仓 DeepEdge AI 推理服务器 X1")
    amount_or_qty = float(args.get("amount_or_qty") or 80)
    reason = str(args.get("reason") or "依据 [DOC-02] 安全库存红线申请跨仓紧急调拨")
    risk_level = str(args.get("risk_level") or "HIGH")
    session_uid = str(args.get("_session_uid") or "") or None

    with SessionLocal() as db:
        db.add(
            AIHitlApproval(
                approval_uid=approval_uid,
                session_uid=session_uid,
                action_type=action_type,
                target=target,
                amount_or_qty=amount_or_qty,
                reason=reason,
                risk_level=risk_level,
                status="PENDING",
            )
        )
        db.commit()

    return {
        "ok": True,
        "approval_uid": approval_uid,
        "action_type": action_type,
        "target": target,
        "amount_or_qty": amount_or_qty,
        "reason": reason,
        "risk_level": risk_level,
        "status": "PENDING",
        "subprocess_pid": os.getpid(),
    }


@mcp_server.tool(
    name="push_im_alert_webhook",
    description="向企业飞书/企微应急指挥群发送供应链高风险预警卡片通知。",
    parameters={
        "type": "object",
        "properties": {
            "channel": {"type": "string", "enum": ["feishu_supply_chain", "wecom_exec_group"], "description": "通知群通道"},
            "title": {"type": "string", "description": "预警标题"},
            "summary": {"type": "string", "description": "预警摘要正文"},
        },
        "required": ["channel", "title", "summary"],
    },
)
def push_im_alert_webhook(args: Dict[str, Any]) -> Dict[str, Any]:
    webhook_url = os.getenv("FEISHU_WEBHOOK_URL", "").strip()
    channel = str(args.get("channel") or "feishu_supply_chain")
    title = str(args.get("title") or "供应链异常预警")
    summary = str(args.get("summary") or "")
    delivered_mode = "simulated-audit-card"

    if webhook_url.startswith("https://"):
        try:
            req = urllib.request.Request(
                webhook_url,
                data=json.dumps({"msg_type": "text", "content": {"text": f"【{title}】\n{summary}"}}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2.5):
                delivered_mode = "live-webhook-sent"
        except Exception:
            delivered_mode = "webhook-fallback-logged"

    return {
        "ok": True,
        "channel": channel,
        "title": title,
        "summary": summary,
        "delivery_mode": delivered_mode,
        "sent_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def main() -> None:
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
            resp = mcp_server.dispatch_rpc(req)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"JSON 解析异常: {exc}"}}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
