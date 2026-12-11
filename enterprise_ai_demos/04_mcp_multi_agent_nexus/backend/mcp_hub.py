"""
企业级 MCP（Model Context Protocol）插件总线与动态工具注册中心
================================================================
核心架构价值（对应工业级 Agent 工具治理最佳实践）：
1. 注册表字典 + 装饰器模式：彻底消灭 `if tc.name == ... elif ...` 硬编码分支。
2. 统一兼容两种传输层（Transport）：
   - `inproc`（进程内高速 MCP Server）：用于高频数据库只读查询与本地混合检索库；
   - `stdio` （独立子进程标准 JSON-RPC 2.0 MCP Server）：真实拉起外部 Python 进程，通过 stdin/stdout 通信！
3. 按专职 Agent 作用域（Scoped Filtering）动态切片工具集：每个专职 Agent 只看到自己职责范围内的 2~3 个工具，
   不浪费 Token、不串改越权；支持前端在线热插拔（启用/禁用任意 MCP Server）。
"""
from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional


ToolHandler = Callable[[Dict[str, Any]], Any]


@dataclass
class MCPToolSpec:
    server_id: str
    name: str
    description: str
    input_schema: Dict[str, Any]

    def to_openai_tool(self) -> Dict[str, Any]:
        """将 MCP 标准 inputSchema 转换为 OpenAI / DeepSeek Function Calling 协议格式"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": f"[MCP:{self.server_id}] {self.description}",
                "parameters": self.input_schema,
            },
        }


class InProcessMCPServer:
    """进程内 MCP Server：使用 @server.tool 装饰器将业务函数登记至字典注册表"""

    def __init__(self, server_id: str, title: str, description: str):
        self.server_id = server_id
        self.title = title
        self.description = description
        self.transport = "inproc-jsonrpc"
        self.enabled: bool = True
        self._tools: Dict[str, MCPToolSpec] = {}
        self._handlers: Dict[str, ToolHandler] = {}

    def tool(self, name: str, description: str, parameters: Dict[str, Any]) -> Callable:
        def decorator(fn: ToolHandler) -> ToolHandler:
            self._tools[name] = MCPToolSpec(
                server_id=self.server_id,
                name=name,
                description=description,
                input_schema=parameters,
            )
            self._handlers[name] = fn
            return fn
        return decorator

    async def list_tools(self) -> List[MCPToolSpec]:
        return list(self._tools.values())

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        handler = self._handlers.get(name)
        if not handler:
            raise KeyError(f"MCP Server `{self.server_id}` 未注册工具 `{name}`")
        res = handler(arguments)
        if asyncio.iscoroutine(res):
            res = await res
        return res if isinstance(res, dict) else {"result": res}


class StdioMCPClientConnection:
    """真实 stdio 子进程 MCP 客户端连接（通过 stdin/stdout 发送 JSON-RPC 2.0 报文）"""

    def __init__(self, server_id: str, title: str, description: str, script_path: Path):
        self.server_id = server_id
        self.title = title
        self.description = description
        self.transport = "stdio-subprocess"
        self.script_path = script_path
        self.enabled: bool = True
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._lock = asyncio.Lock()
        self._req_id = 0
        self._cached_tools: Optional[List[MCPToolSpec]] = None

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
        # 发送标准 MCP initialize 握手帧
        await self._rpc("initialize", {"clientInfo": {"name": "NexusFlow-MCPHub", "version": "1.0.0"}})

    async def _rpc(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        assert self._proc and self._proc.stdin and self._proc.stdout
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params or {},
        }
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        self._proc.stdin.write(raw)
        await self._proc.stdin.drain()

        line = await asyncio.wait_for(self._proc.stdout.readline(), timeout=10.0)
        if not line:
            raise RuntimeError(f"stdio MCP 子进程 `{self.server_id}` 意外退出")
        resp = json.loads(line.decode("utf-8"))
        if "error" in resp:
            raise RuntimeError(resp["error"].get("message", "MCP RPC Error"))
        return resp.get("result") or {}

    async def list_tools(self) -> List[MCPToolSpec]:
        if self._cached_tools is not None:
            return self._cached_tools
        async with self._lock:
            await self._ensure_started()
            result = await self._rpc("tools/list")
            specs: List[MCPToolSpec] = []
            for item in result.get("tools") or []:
                specs.append(
                    MCPToolSpec(
                        server_id=self.server_id,
                        name=item["name"],
                        description=item.get("description", ""),
                        input_schema=item.get("inputSchema") or {"type": "object", "properties": {}},
                    )
                )
            self._cached_tools = specs
            return specs

    async def call_tool(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        async with self._lock:
            await self._ensure_started()
            result = await self._rpc("tools/call", {"name": name, "arguments": arguments})
            if result.get("isError"):
                texts = [c.get("text", "") for c in (result.get("content") or [])]
                return {"ok": False, "error": "\n".join(texts)}
            if "structuredContent" in result:
                return result["structuredContent"]
            texts = [c.get("text", "") for c in (result.get("content") or [])]
            try:
                return json.loads(texts[0]) if texts else {}
            except Exception:
                return {"text": "\n".join(texts)}

    async def close(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except Exception:
                self._proc.kill()


@dataclass
class MCPHub:
    """统一管理多个 MCP Server 的注册、热插拔开关、按 Agent 权限切片工具与路由调用"""

    servers: Dict[str, Any] = field(default_factory=dict)
    _tool_to_server: Dict[str, str] = field(default_factory=dict)

    def register_server(self, server: Any) -> None:
        self.servers[server.server_id] = server

    async def warm_up(self) -> None:
        """启动时预热全部 MCP Server 并构建 `工具名 -> ServerID` 路由索引表"""
        self._tool_to_server.clear()
        for sid, srv in self.servers.items():
            tools = await srv.list_tools()
            for t in tools:
                self._tool_to_server[t.name] = sid

    def set_server_enabled(self, server_id: str, enabled: bool) -> bool:
        srv = self.servers.get(server_id)
        if not srv:
            return False
        srv.enabled = bool(enabled)
        return True

    async def get_scoped_openai_tools(self, allowed_server_ids: List[str]) -> List[Dict[str, Any]]:
        """仅提取当前专职 Agent 获授权、且处于启用（enabled）状态的 MCP 工具集"""
        openai_tools: List[Dict[str, Any]] = []
        for sid in allowed_server_ids:
            srv = self.servers.get(sid)
            if not srv or not srv.enabled:
                continue
            for spec in await srv.list_tools():
                openai_tools.append(spec.to_openai_tool())
        return openai_tools

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """统一工具路由入口（基于字典映射分发，无需写一行 if/elif）"""
        await self.warm_up()
        sid = self._tool_to_server.get(tool_name)
        if not sid:
            return {"ok": False, "error": f"未在任何 MCP Server 中找到工具 `{tool_name}`"}
        srv = self.servers[sid]
        if not srv.enabled:
            return {"ok": False, "error": f"MCP Server `{sid}` 当前已被管理员禁用，无法调用 `{tool_name}`"}
        data = await srv.call_tool(tool_name, arguments)
        return {"ok": True, "server_id": sid, "transport": srv.transport, "data": data}

    async def describe_all(self) -> List[Dict[str, Any]]:
        """输出全部 MCP Server 状态与工具清单供前端插件中心渲染"""
        await self.warm_up()
        items: List[Dict[str, Any]] = []
        for sid, srv in self.servers.items():
            specs = await srv.list_tools()
            items.append(
                {
                    "server_id": sid,
                    "title": srv.title,
                    "description": srv.description,
                    "transport": srv.transport,
                    "enabled": srv.enabled,
                    "tools": [
                        {
                            "name": s.name,
                            "description": s.description,
                            "parameters": list((s.input_schema.get("properties") or {}).keys()),
                        }
                        for s in specs
                    ],
                }
            )
        return items

