"""
装饰器工具注册中心 + Scoped 最小权限切片（彻底消灭 Agent 循环中的 if/elif）
===========================================================================
每个工具声明所属 `scope`（对应专职子 Agent 权限域），执行时自动注入当前用户身份上下文 `CurrentUser` 与 `session_uid`。
"""
from __future__ import annotations

import asyncio
import json
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List

from app.agents.guardrails import validate_readonly_mysql
from app.core.security import CurrentUser
from app.db.models import AIHitlApproval
from app.db.mysql import SessionLocal, execute_readonly_sql, inspect_business_tables_ddl
from app.services.rag_service import rag_service


@dataclass
class ToolContext:
    user: CurrentUser
    session_uid: str


@dataclass
class RegisteredTool:
    name: str
    scope: str
    description: str
    parameters: Dict[str, Any]
    handler: Callable[[Dict[str, Any], ToolContext], Any]

    def to_openai_schema(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, RegisteredTool] = {}

    def register(self, name: str, scope: str, description: str, parameters: Dict[str, Any]) -> Callable:
        def decorator(fn: Callable[[Dict[str, Any], ToolContext], Any]) -> Callable:
            self._tools[name] = RegisteredTool(
                name=name,
                scope=scope,
                description=description,
                parameters=parameters,
                handler=fn,
            )
            return fn

        return decorator

    def get_scoped_schemas(self, scope: str) -> List[Dict[str, Any]]:
        return [t.to_openai_schema() for t in self._tools.values() if t.scope == scope]

    async def invoke(self, name: str, args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        tool = self._tools.get(name)
        if not tool:
            return {"ok": False, "error": f"未注册的工具: {name}"}
        res = tool.handler(args, ctx)
        if asyncio.iscoroutine(res):
            res = await res
        return res if isinstance(res, dict) else {"ok": True, "result": res}


tool_registry = ToolRegistry()


# ======================== 1. DataAnalyst 只读 MySQL 工具组 ========================

@tool_registry.register(
    name="inspect_erp_schema",
    scope="data_analyst",
    description="查看 MySQL 业务库中 `biz_regional_orders` 与 `biz_warehouse_inventory` 的建表 DDL 与采样数据。",
    parameters={"type": "object", "properties": {}},
)
def inspect_erp_schema(_: Dict[str, Any], __: ToolContext) -> Dict[str, Any]:
    return {"ok": True, "schema": inspect_business_tables_ddl()}


@tool_registry.register(
    name="query_erp_sql",
    scope="data_analyst",
    description="在 MySQL READ ONLY 只读事务下查询 `biz_regional_orders` 或 `biz_warehouse_inventory`，并声明前端可视化图表配置。",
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


# ======================== 2. KnowledgeRAG 权限隔离检索工具组 ========================

@tool_registry.register(
    name="search_enterprise_kb",
    scope="knowledge_rag",
    description="混合检索企业 SOP 知识库（自动按当前登录用户的角色与部门执行 Pre-filtering 权限过滤）。",
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "检索关键词，如：暴雨延误赔付标准 安全库存跨仓调拨"},
            "top_k": {"type": "integer", "description": "返回条数（默认 3）"},
        },
        "required": ["query"],
    },
)
def search_enterprise_kb(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    q = str(args.get("query") or "")
    top_k = int(args.get("top_k") or 3)
    hits = rag_service.search(q, user=ctx.user, top_k=top_k)
    return {"ok": True, "query": q, "user_role": ctx.user.role, "user_dept": ctx.user.dept_id, "hits": hits}


# ======================== 3. OpsExecutor 天气与 HITL 审批提案工具组 ========================

CITY_COORDS_AND_LOGISTICS = {
    "深圳": (22.5431, 114.0579, "雷阵雨 24.5°C", "华南分拨仓暴雨橙色预警", 14),
    "上海": (31.2304, 121.4737, "多云 17.0°C", "华东总仓正常作业", 0),
    "北京": (39.9042, 116.4074, "晴朗 8.5°C", "华北干线正常", 2),
    "杭州": (30.2741, 120.1551, "多云 15.5°C", "中心仓运力充足", 0),
    "广州": (23.1291, 113.2644, "阵雨 23.8°C", "干线轻度缓行", 5),
    "成都": (30.5728, 104.0668, "阴天 14.0°C", "西南分拨正常", 0),
}


@tool_registry.register(
    name="get_city_logistics_weather",
    scope="ops_executor",
    description="查询指定城市的实时天气状况、仓储分拨中心运转状态与预计物流延误小时数。",
    parameters={
        "type": "object",
        "properties": {"city": {"type": "string", "description": "城市名称，如：深圳、上海、北京"}},
        "required": ["city"],
    },
)
def get_city_logistics_weather(args: Dict[str, Any], _: ToolContext) -> Dict[str, Any]:
    city = str(args.get("city") or "深圳").strip().rstrip("市")
    lat, lon, fallback_w, hub_status, delay_h = CITY_COORDS_AND_LOGISTICS.get(
        city, (31.2304, 121.4737, "多云 19.0°C", "正常运转", 0)
    )
    live_weather = fallback_w
    try:
        url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(
            {"latitude": lat, "longitude": lon, "current": "temperature_2m,weather_code", "timezone": "auto"}
        )
        with urllib.request.urlopen(url, timeout=1.8) as resp:
            data = json.loads(resp.read().decode("utf-8")).get("current") or {}
            if "temperature_2m" in data:
                live_weather = f"{fallback_w.split()[0]} {data['temperature_2m']}°C (实时)"
    except Exception:
        pass

    return {
        "ok": True,
        "city": city,
        "weather": live_weather,
        "hub_status": hub_status,
        "delay_hours": delay_h,
        "sla_risk": "HIGH" if delay_h >= 12 else ("MEDIUM" if delay_h >= 4 else "LOW"),
    }


@tool_registry.register(
    name="propose_hitl_action",
    scope="ops_executor",
    description="提交高风险业务执行提案（跨仓紧急调拨或客户赔付代金券）。仅向 MySQL 写入 PENDING 待审批单，需 admin 人工批准后才真实改库。",
    parameters={
        "type": "object",
        "properties": {
            "action_type": {
                "type": "string",
                "enum": ["emergency_transfer", "compensation_voucher"],
                "description": "动作类型：emergency_transfer(跨仓紧急调拨) / compensation_voucher(VIP赔付代金券)",
            },
            "target": {"type": "string", "description": "目标对象（如：深圳核心仓 DeepEdge 推理服务器 X1）"},
            "amount_or_qty": {"type": "number", "description": "调拨数量（台）或赔付总金额（元）"},
            "reason": {"type": "string", "description": "申请依据及引用的 SOP 文档编号"},
            "risk_level": {"type": "string", "enum": ["HIGH", "MEDIUM"], "description": "风险级别"},
        },
        "required": ["action_type", "target", "amount_or_qty", "reason", "risk_level"],
    },
)
def propose_hitl_action(args: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
    approval_uid = f"APR-{datetime.now().strftime('%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    action_type = str(args.get("action_type") or "emergency_transfer")
    target = str(args.get("target") or "深圳核心仓 DeepEdge AI 推理服务器 X1")
    amount_or_qty = float(args.get("amount_or_qty") or 80)
    reason = str(args.get("reason") or "依据 [DOC-02] 安全库存红线触发跨仓调拨")
    risk_level = str(args.get("risk_level") or "HIGH")

    with SessionLocal() as db:
        record = AIHitlApproval(
            approval_uid=approval_uid,
            session_uid=ctx.session_uid,
            action_type=action_type,
            target=target,
            amount_or_qty=amount_or_qty,
            reason=reason,
            risk_level=risk_level,
            status="PENDING",
        )
        db.add(record)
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
    }
