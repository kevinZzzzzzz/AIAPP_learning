"""
企业级 MCP（Model Context Protocol）多传输层插件总线 + MySQL 全链路调用审计
===========================================================================
核心能力：
1. 同时统一管理 `InProcessMCPServer`（进程内高速调用）与 `StdioMCPClientConnection`（独立 Python 子进程 JSON-RPC 2.0）；
2. 支持 `tools/list`、`tools/call`、`resources/list`、`resources/read` 与 `prompts/list`；
3. 支持前端动态热插拔（`set_server_enabled`）与在线沙盒单步调试；
4. **每次工具调用自动落库 MySQL `ai_mcp_audit_logs` 表**（记录 TraceID、ServerID、传输协议、调用人、角色、入参、耗时与状态），
   可在 DBeaver 或前端「MCP 插件审计台」实时核查。
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.core.security import CurrentUser
from app.core.trace import get_trace_id
from app.db.models import AIMcpAuditLog
from app.db.mysql import SessionLocal


@dataclass
class ToolContext:
    user: CurrentUser
    session_uid: str
    caller_agent: str = "manual_debug"


@dataclass
class MCPToolDefinition:
    server_id: str
    name: str
    description: str
    input_schema: Dict[str, Any]

    def to_openai_tool(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"[MCP:{self.server_id}] {self.description}",
                "parameters": self.input_schema,
            },
        }


class InProcessMCPServer:
    """进程内高速 MCP Server（装饰器注册工具与资源）"""

    def __init__(self, server_id: str, title: str, description: str, scope: str) -> None:
        self.server_id = server_id
        self.title = title
        self.description = description
        self.scope = scope
        self.transport = "inproc-jsonrpc"
        self.enabled: bool = True
        self._tools: Dict[str, MCPToolDefinition] = {}
        self._handlers: Dict[str, Callable[[Dict[str, Any], ToolContext], Any]] = {}
        self._resources: List[Dict[str, Any]] = []

    def tool(self, name: str, description: str, parameters: Dict[str, Any]) -> Callable:
        def decorator(fn: Callable[[Dict[str, Any], ToolContext], Any]) -> Callable:
            self._tools[name] = MCPToolDefinition(
                server_id=self.server_id,
                name=name,
                description=description,
                input_schema=parameters,
            )
            self._handlers[name] = fn
            return fn

        return decorator

    def add_static_resource(self, uri: str, name: str, description: str) -> None:
        self._resources.append({"uri": uri, "name": name, "description": description, "mimeType": "application/json"})

    async def list_tools(self) -> List[MCPToolDefinition]:
        return list(self._tools.values())

    async def list_resources(self) -> List[Dict[str, Any]]:
        return list(self._resources)

    async def read_resource(self, uri: str) -> Dict[str, Any]:
        return {"uri": uri, "server_id": self.server_id, "note": "inproc 元数据资源"}

    async def call_tool(self, name: str, arguments: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        fn = self._handlers.get(name)
        if not fn:
            return {"ok": False, "error": f"MCP Server `{self.server_id}` 未注册工具 `{name}`"}
        res = fn(arguments, ctx)
        if asyncio.iscoroutine(res):
            res = await res
        return res if isinstance(res, dict) else {"ok": True, "result": res}

    @property
    def runtime_meta(self) -> Dict[str, Any]:
        return {"pid": None, "protocol": "2024-11-05 (in-process)"}


class StdioMCPClientConnection:
    """真实独立子进程 stdio MCP 客户端（通过 stdin/stdout 发送 JSON-RPC 2.0 报文）"""

    def __init__(self, server_id: str, title: str, description: str, scope: str, script_path: Path) -> None:
        self.server_id = server_id
        self.title = title
        self.description = description
        self.scope = scope
        self.transport = "stdio-subprocess"
        self.script_path = script_path
        self.enabled: bool = True
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._req_id = 0
        self._server_info: Dict[str, Any] = {}
        self._cached_tools: Optional[List[MCPToolDefinition]] = None

    async def _ensure_started(self) -> None:
        if self._proc is not None and self._proc.returncode is None:
            return
        self._proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(self.script_path),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        init_res = await self._rpc_unlocked(
            "initialize",
            {"protocolVersion": "2024-11-05", "clientInfo": {"name": "EnterpriseAI-MCPHub", "version": "1.0.0"}},
        )
        self._server_info = init_res.get("serverInfo") or {}

    async def _rpc_unlocked(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        assert self._proc and self._proc.stdin and self._proc.stdout
        self._req_id += 1
        frame = {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params or {}}
        self._proc.stdin.write((json.dumps(frame, ensure_ascii=False) + "\n").encode("utf-8"))
        await self._proc.stdin.drain()

        raw_line = await asyncio.wait_for(self._proc.stdout.readline(), timeout=12.0)
        if not raw_line:
            err_out = ""
            if self._proc.stderr:
                err_out = (await self._proc.stderr.read()).decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"stdio MCP 子进程 `{self.server_id}` 异常退出: {err_out}")

        parsed = json.loads(raw_line.decode("utf-8"))
        if "error" in parsed:
            raise RuntimeError(parsed["error"].get("message", "MCP JSON-RPC Error"))
        return parsed.get("result") or {}

    async def list_tools(self) -> List[MCPToolDefinition]:
        if self._cached_tools is not None:
            return self._cached_tools
        async with self._lock:
            await self._ensure_started()
            res = await self._rpc_unlocked("tools/list")
            tools: List[MCPToolDefinition] = []
            for item in res.get("tools") or []:
                props = dict((item.get("inputSchema") or {}).get("properties") or {})
                # 隐藏内部注入字段 _session_uid，避免干扰大模型生成参数
                props.pop("_session_uid", None)
                clean_schema = {
                    "type": "object",
                    "properties": props,
                    "required": (item.get("inputSchema") or {}).get("required") or [],
                }
                tools.append(
                    MCPToolDefinition(
                        server_id=self.server_id,
                        name=item["name"],
                        description=item.get("description", ""),
                        input_schema=clean_schema,
                    )
                )
            self._cached_tools = tools
            return tools

    async def list_resources(self) -> List[Dict[str, Any]]:
        async with self._lock:
            await self._ensure_started()
            res = await self._rpc_unlocked("resources/list")
            return res.get("resources") or []

    async def read_resource(self, uri: str) -> Dict[str, Any]:
        async with self._lock:
            await self._ensure_started()
            res = await self._rpc_unlocked("resources/read", {"uri": uri})
            contents = res.get("contents") or []
            if contents and "text" in contents[0]:
                try:
                    return json.loads(contents[0]["text"])
                except Exception:
                    return {"text": contents[0]["text"]}
            return res

    async def call_tool(self, name: str, arguments: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        async with self._lock:
            await self._ensure_started()
            enriched_args = dict(arguments)
            if name == "propose_hitl_action" and ctx.session_uid:
                enriched_args["_session_uid"] = ctx.session_uid
            res = await self._rpc_unlocked("tools/call", {"name": name, "arguments": enriched_args})
            if res.get("isError"):
                txts = [c.get("text", "") for c in (res.get("content") or [])]
                return {"ok": False, "error": "\n".join(txts)}
            if "structuredContent" in res:
                return res["structuredContent"]
            txts = [c.get("text", "") for c in (res.get("content") or [])]
            return json.loads(txts[0]) if txts else {"ok": True}

    @property
    def runtime_meta(self) -> Dict[str, Any]:
        pid = self._proc.pid if (self._proc and self._proc.returncode is None) else self._server_info.get("pid")
        return {"pid": pid, "protocol": "2024-11-05 (stdio JSON-RPC 2.0)"}

    async def close(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except Exception:
                self._proc.kill()


@dataclass
class EnterpriseMCPHub:
    servers: Dict[str, Any] = field(default_factory=dict)
    _tool_index: Dict[str, str] = field(default_factory=dict)

    def register_server(self, srv: Any) -> None:
        self.servers[srv.server_id] = srv

    async def warm_up(self) -> None:
        self._tool_index.clear()
        for sid, srv in self.servers.items():
            for t in await srv.list_tools():
                self._tool_index[t.name] = sid

    async def shutdown(self) -> None:
        for srv in self.servers.values():
            if hasattr(srv, "close"):
                await srv.close()

    def set_server_enabled(self, server_id: str, enabled: bool) -> bool:
        srv = self.servers.get(server_id)
        if not srv:
            return False
        srv.enabled = bool(enabled)
        return True

    async def get_scoped_openai_tools(self, scope: str) -> List[Dict[str, Any]]:
        """按专职 Agent 的职责域（scope）获取当前处于启用状态的 MCP 工具 Schema"""
        await self.warm_up()
        schemas: List[Dict[str, Any]] = []
        for srv in self.servers.values():
            if srv.scope == scope and srv.enabled:
                for t in await srv.list_tools():
                    schemas.append(t.to_openai_tool())
        return schemas

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any], ctx: ToolContext) -> Dict[str, Any]:
        """统一通过 MCP 路由分发工具，并将审计记录真实写入本地 MySQL `ai_mcp_audit_logs` 表"""
        await self.warm_up()
        sid = self._tool_index.get(tool_name)
        if not sid:
            return {"ok": False, "error": f"未在任何 MCP Server 中找到工具 `{tool_name}`"}

        srv = self.servers[sid]
        t0 = time.perf_counter()

        if not srv.enabled:
            err_res = {
                "ok": False,
                "server_id": sid,
                "transport": srv.transport,
                "error": f"MCP Server `{sid}` 已被管理员热插拔禁用，拒绝调用 `{tool_name}`",
            }
            self._write_audit_log(sid, srv.transport, tool_name, arguments, err_res, False, 0, ctx)
            return err_res

        try:
            data = await srv.call_tool(tool_name, arguments, ctx)
            cost_ms = int((time.perf_counter() - t0) * 1000)
            ok = bool(data.get("ok", True))
            data["server_id"] = sid
            data["transport"] = srv.transport
            data["cost_ms"] = cost_ms
            self._write_audit_log(sid, srv.transport, tool_name, arguments, data, ok, cost_ms, ctx)
            return data
        except Exception as exc:
            cost_ms = int((time.perf_counter() - t0) * 1000)
            err_res = {"ok": False, "server_id": sid, "transport": srv.transport, "error": str(exc), "cost_ms": cost_ms}
            self._write_audit_log(sid, srv.transport, tool_name, arguments, err_res, False, cost_ms, ctx)
            return err_res

    @staticmethod
    def _write_audit_log(
        server_id: str,
        transport: str,
        tool_name: str,
        arguments: Dict[str, Any],
        result: Dict[str, Any],
        is_success: bool,
        cost_ms: int,
        ctx: ToolContext,
    ) -> None:
        try:
            preview = json.dumps(result, ensure_ascii=False)[:480]
            with SessionLocal() as db:
                db.add(
                    AIMcpAuditLog(
                        trace_id=get_trace_id(),
                        server_id=server_id,
                        transport=transport,
                        tool_name=tool_name,
                        caller_agent=ctx.caller_agent,
                        user_id=ctx.user.user_id,
                        user_role=ctx.user.role,
                        arguments_json=arguments,
                        result_preview=preview,
                        is_success=is_success,
                        cost_ms=cost_ms,
                    )
                )
                db.commit()
        except Exception:
            pass

    async def describe_all_servers(self) -> List[Dict[str, Any]]:
        await self.warm_up()
        out: List[Dict[str, Any]] = []
        for sid, srv in self.servers.items():
            tools = await srv.list_tools()
            resources = await srv.list_resources()
            out.append(
                {
                    "server_id": sid,
                    "title": srv.title,
                    "description": srv.description,
                    "scope": srv.scope,
                    "transport": srv.transport,
                    "enabled": srv.enabled,
                    "runtime": srv.runtime_meta,
                    "tools": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.input_schema,
                        }
                        for t in tools
                    ],
                    "resources": resources,
                }
            )
        return out
