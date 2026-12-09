"""
零外部依赖的高性能异步 HTTP + SSE 微型服务端框架
==================================================
让每个 Demo 在任何 Python 3.9+ 环境（无需安装 FastAPI/Uvicorn）下都能一键启动：
- 支持 GET / POST JSON 路由
- 支持单页 Web 应用 HTML 托管
- 支持真实的 `text/event-stream` Server-Sent Events 流式推送（前端 Agent 轨迹实时渲染）
"""
from __future__ import annotations

import asyncio
import json
import traceback
import urllib.parse
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Optional, Tuple


class MiniApp:
    """
    轻量级异步 HTTP/1.1 + SSE 微框架（基于 asyncio.start_server 原生字节流解析）
    - 内置全套 CORS 跨域头（Access-Control-Allow-Origin: *），天然支持 Vite / React 前端直连或代理调用
    - 支持 GET / POST JSON 接口注册与 POST text/event-stream 流式推送
    """
    def __init__(self, title: str):
        self.title = title
        self.routes: Dict[Tuple[str, str], Callable[[Dict[str, Any]], Awaitable[Any]]] = {} # 存放普通接口
        self.sse_routes: Dict[Tuple[str, str], Callable[[Dict[str, Any]], AsyncIterator[Dict[str, Any]]]] = {} # 存放流式接口
        self.index_html: str = ""

    def set_html(self, html: str) -> None: # 设置访问根路径 / 时返回的提示网页
        self.index_html = html

    def get(self, path: str) -> Callable:
        def decorator(fn: Callable[[Dict[str, Any]], Awaitable[Any]]) -> Callable:
            self.routes[("GET", path)] = fn
            return fn
        return decorator

    def post(self, path: str) -> Callable:
        def decorator(fn: Callable[[Dict[str, Any]], Awaitable[Any]]) -> Callable:
            self.routes[("POST", path)] = fn
            return fn
        return decorator

    def sse(self, path: str, method: str = "POST") -> Callable:
        def decorator(fn: Callable[[Dict[str, Any]], AsyncIterator[Dict[str, Any]]]) -> Callable:
            self.sse_routes[(method.upper(), path)] = fn
            return fn
        return decorator

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            # 请求行解析
            request_line = await asyncio.wait_for(reader.readline(), timeout=15.0)
            if not request_line:
                writer.close()
                return
            parts = request_line.decode("utf-8", errors="replace").strip().split(" ")
            if len(parts) < 2:
                writer.close()
                return
            method, raw_target = parts[0].upper(), parts[1]
            parsed_url = urllib.parse.urlsplit(raw_target)
            path = parsed_url.path
            query_params = dict(urllib.parse.parse_qsl(parsed_url.query))

            # 请求头解析
            headers: Dict[str, str] = {}
            while True:
                hline = await reader.readline()
                if not hline or hline in (b"\r\n", b"\n"):
                    break
                decoded = hline.decode("utf-8", errors="replace").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()

            # CORS 预检放行 0. 处理浏览器跨域预检请求（CORS Preflight OPTIONS）
            if method == "OPTIONS":
                await self._send_raw(writer, 204, "No Content", "text/plain", b"")
                return
            # 请求体读取
            content_length = int(headers.get("content-length", "0") or "0")
            body_bytes = await reader.readexactly(content_length) if content_length > 0 else b""
            payload: Dict[str, Any] = dict(query_params)
            if body_bytes:
                try:
                    parsed_body = json.loads(body_bytes.decode("utf-8"))
                    if isinstance(parsed_body, dict):
                        payload.update(parsed_body)
                except json.JSONDecodeError:
                    payload["_raw"] = body_bytes.decode("utf-8", errors="replace")

            # 1. 首页 HTML
            if method == "GET" and path == "/":
                await self._send_raw(
                    writer,
                    200,
                    "OK",
                    "text/html; charset=utf-8",
                    self.index_html.encode("utf-8"),
                )
                return

            # 2. SSE 流式路由
            if (method, path) in self.sse_routes:
                sse_head = (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: text/event-stream; charset=utf-8\r\n"
                    "Cache-Control: no-cache\r\n"
                    "Connection: keep-alive\r\n"
                    "Access-Control-Allow-Origin: *\r\n\r\n"
                )
                writer.write(sse_head.encode("utf-8"))
                await writer.drain()
                try:
                    # 监听上层 Agent 吐出的每一个事件，拼成标准 SSE 帧格式
                    async for event in self.sse_routes[(method, path)](payload):
                        evt_type = event.get("event", "message")
                        data_json = json.dumps(event.get("data", {}), ensure_ascii=False)
                        chunk = f"event: {evt_type}\ndata: {data_json}\n\n"
                        writer.write(chunk.encode("utf-8"))
                        await writer.drain()
                except Exception as exc:
                    err_json = json.dumps({"message": str(exc)}, ensure_ascii=False)
                    writer.write(f"event: error\ndata: {err_json}\n\n".encode("utf-8"))
                    await writer.drain()
                return

            # 3. 普通 JSON 路由
            if (method, path) in self.routes:
                result = await self.routes[(method, path)](payload)
                body = json.dumps(result, ensure_ascii=False).encode("utf-8")
                await self._send_raw(writer, 200, "OK", "application/json; charset=utf-8", body)
                return

            await self._send_raw(
                writer,
                404,
                "Not Found",
                "application/json; charset=utf-8",
                json.dumps({"error": f"Route {method} {path} not found"}).encode("utf-8"),
            )
        except Exception as exc:
            traceback.print_exc()
            try:
                err_bytes = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
                await self._send_raw(writer, 500, "Internal Server Error", "application/json; charset=utf-8", err_bytes)
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _send_raw(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        content_type: str,
        body: bytes,
    ) -> None:
        head = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Access-Control-Allow-Origin: *\r\n"
            f"Access-Control-Allow-Headers: Content-Type, Authorization\r\n"
            f"Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
            f"Connection: close\r\n\r\n"
        )
        writer.write(head.encode("utf-8") + body)
        await writer.drain()

    async def serve(self, host: str = "127.0.0.1", port: int = 8001) -> None:
        server = await asyncio.start_server(self.handle_client, host, port)
        print(f"\n🚀 [{self.title}] 已启动！")
        print(f"👉 浏览器打开: http://{host}:{port}")
        print("   按 Ctrl+C 停止服务\n")
        async with server:
            await server.serve_forever()
