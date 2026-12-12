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
        """注册 GET 接口装饰器（类比 FastAPI 的 @app.get，本质是把处理函数存进 routes 字典）"""
        def decorator(fn: Callable[[Dict[str, Any]], Awaitable[Any]]) -> Callable:
            self.routes[("GET", path)] = fn
            return fn
        return decorator

    def post(self, path: str) -> Callable:
        """注册 POST 接口装饰器（类比 FastAPI 的 @app.post）"""
        def decorator(fn: Callable[[Dict[str, Any]], Awaitable[Any]]) -> Callable:
            self.routes[("POST", path)] = fn
            return fn
        return decorator

    def sse(self, path: str, method: str = "POST") -> Callable:
        """注册 SSE 流式接口装饰器（对应 AsyncIterator 异步生成器，类似 FastAPI 的 StreamingResponse）"""
        def decorator(fn: Callable[[Dict[str, Any]], AsyncIterator[Dict[str, Any]]]) -> Callable:
            self.sse_routes[(method.upper(), path)] = fn
            return fn
        return decorator

    async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """
        处理单个客户端 TCP 连接的完整 HTTP 生命周期：
        读取请求行 -> 读取请求头 -> 处理 CORS 预检 -> 读取请求体 -> 路由分发 -> 返回响应 -> 关闭连接
        """
        try:
            # 1. 解析 HTTP 请求行，例如: b"POST /api/query_stream?debug=1 HTTP/1.1\r\n"
            # 设置 15 秒超时，防止客户端建立连接后一直不发数据占用协程
            request_line = await asyncio.wait_for(reader.readline(), timeout=15.0)
            if not request_line:
                writer.close()
                return
            parts = request_line.decode("utf-8", errors="replace").strip().split(" ")
            if len(parts) < 2:
                writer.close()
                return
            method, raw_target = parts[0].upper(), parts[1]
            # 拆分路径与 URL 查询参数（如 /api/meta?a=1 -> path="/api/meta", query="a=1"）
            parsed_url = urllib.parse.urlsplit(raw_target)
            path = parsed_url.path
            query_params = dict(urllib.parse.parse_qsl(parsed_url.query))

            # 2. 逐行解析 HTTP 请求头，直到遇到空行（\r\n）为止（HTTP 协议规定 Header 与 Body 之间用空行分隔）
            headers: Dict[str, str] = {}
            while True:
                hline = await reader.readline()
                if not hline or hline in (b"\r\n", b"\n"):
                    break
                decoded = hline.decode("utf-8", errors="replace").strip()
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    headers[k.strip().lower()] = v.strip()  # Header 键名统一转小写方便读取

            # 3. 处理浏览器跨域预检请求（CORS Preflight）：前端发带 JSON Body 的 POST 前会自动先发 OPTIONS
            if method == "OPTIONS":
                await self._send_raw(writer, 204, "No Content", "text/plain", b"")
                return

            # 4. 根据 Content-Length 精确读取请求体字节流，并与 URL query 参数合并成统一 payload 字典
            content_length = int(headers.get("content-length", "0") or "0")
            body_bytes = await reader.readexactly(content_length) if content_length > 0 else b""
            payload: Dict[str, Any] = dict(query_params)
            if body_bytes:
                try:
                    parsed_body = json.loads(body_bytes.decode("utf-8"))
                    if isinstance(parsed_body, dict):
                        payload.update(parsed_body)
                except json.JSONDecodeError:
                    # 非 JSON 格式的原始文本兜底保留
                    payload["_raw"] = body_bytes.decode("utf-8", errors="replace")

            # 5. 路由分发 A：根路径返回静态 HTML 引导页
            if method == "GET" and path == "/":
                await self._send_raw(
                    writer,
                    200,
                    "OK",
                    "text/html; charset=utf-8",
                    self.index_html.encode("utf-8"),
                )
                return

            # 6. 路由分发 B：SSE 流式长连接推送（不写 Content-Length，保持连接持续吐出数据块）
            if (method, path) in self.sse_routes:
                sse_head = (
                    "HTTP/1.1 200 OK\r\n"
                    "Content-Type: text/event-stream; charset=utf-8\r\n"  # 声明为 SSE 事件流
                    "Cache-Control: no-cache\r\n"                         # 禁止代理/浏览器缓存流数据
                    "Connection: keep-alive\r\n"                          # 保持 TCP 长连接直到推送结束
                    "Access-Control-Allow-Origin: *\r\n\r\n"              # 空行 \r\n\r\n 表示响应头结束
                )
                writer.write(sse_head.encode("utf-8"))
                await writer.drain()  # 立即把响应头刷给客户端，无需等整个回答生成完
                try:
                    # 消费业务层 async generator 产出的事件，按标准 SSE 格式推送：
                    # event: <事件名>\ndata: <JSON字符串>\n\n（两个换行表示一条完整事件结束）
                    async for event in self.sse_routes[(method, path)](payload):
                        evt_type = event.get("event", "message")
                        data_json = json.dumps(event.get("data", {}), ensure_ascii=False)
                        chunk = f"event: {evt_type}\ndata: {data_json}\n\n"
                        writer.write(chunk.encode("utf-8"))
                        await writer.drain()  # 每吐出一块就刷新缓冲区（流式打字机效果的关键）
                except Exception as exc:
                    err_json = json.dumps({"message": str(exc)}, ensure_ascii=False)
                    writer.write(f"event: error\ndata: {err_json}\n\n".encode("utf-8"))
                    await writer.drain()
                return

            # 7. 路由分发 C：普通一次性 JSON 接口
            if (method, path) in self.routes:
                result = await self.routes[(method, path)](payload)
                body = json.dumps(result, ensure_ascii=False).encode("utf-8")
                await self._send_raw(writer, 200, "OK", "application/json; charset=utf-8", body)
                return

            # 未命中任何路由，返回 404
            await self._send_raw(
                writer,
                404,
                "Not Found",
                "application/json; charset=utf-8",
                json.dumps({"error": f"Route {method} {path} not found"}).encode("utf-8"),
            )
        except Exception as exc:
            # 兜底捕获未处理异常，返回 500 JSON 错误，避免进程崩溃
            traceback.print_exc()
            try:
                err_bytes = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
                await self._send_raw(writer, 500, "Internal Server Error", "application/json; charset=utf-8", err_bytes)
            except Exception:
                pass
        finally:
            # 无论成功或异常，确保关闭底层 Socket 防止连接泄漏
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
        """手动拼装标准 HTTP/1.1 响应报文：状态行 + 响应头 + 空行(\\r\\n\\r\\n) + 响应体"""
        head = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"                 # 告诉客户端 Body 有多少字节
            f"Access-Control-Allow-Origin: *\r\n"               # 允许任意前端源跨域访问
            f"Access-Control-Allow-Headers: Content-Type, Authorization\r\n"
            f"Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
            f"Connection: close\r\n\r\n"                        # 短连接：发完即关闭（简单稳定）
        )
        writer.write(head.encode("utf-8") + body)
        await writer.drain()

    async def serve(self, host: str = "127.0.0.1", port: int = 8001) -> None:
        """启动原生 asyncio TCP 服务器，每当有新请求连入时自动调度 self.handle_client 协程"""
        server = await asyncio.start_server(self.handle_client, host, port)
        print(f"\n🚀 [{self.title}] 已启动！")
        print(f"👉 浏览器打开: http://{host}:{port}")
        print("   按 Ctrl+C 停止服务\n")
        async with server:
            await server.serve_forever()
