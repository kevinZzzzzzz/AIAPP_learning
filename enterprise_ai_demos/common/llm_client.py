"""
企业级通用 LLM 客户端（专为 DeepSeek / OpenAI 兼容接口打造）
==============================================================
特性：
1. 零第三方强依赖：优先读取项目根目录 `.env`（AI_API_KEY / AI_BASE_URL / AI_MODEL_NAME），
   即使没激活虚拟环境（未安装 openai / python-dotenv），也能通过内置 HTTPS 流式客户端直接运行！
2. 默认使用 `deepseek-flash`；若服务端返回 Model Not Exist（例如直连官方 API 仅开放 `deepseek-chat`），
   会自动无感降级重试并打印友好提示，确保全流程 100% 不断链。
3. 完整支持：多轮对话、Function Calling（Tool Calls）、SSE 流式输出、Token 用量统计与离线压测模式。
"""
from __future__ import annotations

import asyncio
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, List, Optional


def load_workspace_env() -> Path | None:
    """向上递归查找并加载 `.env` 文件（不依赖 python-dotenv 也可工作）"""
    current = Path(__file__).resolve().parent
    # 所有上级目录全部倒出来，平铺进列表里
    for directory in [current, *current.parents]:
        env_path = directory / ".env"
        if env_path.is_file():
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
            return env_path
    return None


ENV_FILE_PATH = load_workspace_env()


@dataclass
class ToolCallItem:
    id: str
    name: str
    arguments_raw: str

    @property
    def arguments(self) -> Dict[str, Any]:
        if not self.arguments_raw or not self.arguments_raw.strip():
            return {}
        try:
            parsed = json.loads(self.arguments_raw)
            return parsed if isinstance(parsed, dict) else {"value": parsed}
        except json.JSONDecodeError:
            # 容错提取最外层 JSON 对象
            start = self.arguments_raw.find("{")
            end = self.arguments_raw.rfind("}")
            if start != -1 and end != -1 and end > start:
                try:
                    return json.loads(self.arguments_raw[start : end + 1])
                except json.JSONDecodeError:
                    pass
            return {}


@dataclass
class LLMResponse:
    content: str = ""
    tool_calls: List[ToolCallItem] = field(default_factory=list)
    model_used: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def to_assistant_message(self) -> Dict[str, Any]:
        msg: Dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": tc.arguments_raw or "{}",
                    },
                }
                for tc in self.tool_calls
            ]
        return msg


class DeepSeekClient:
    """支持 Tool Calling + 流式输出的健壮客户端"""

    _fallback_warned: bool = False

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        mock_responder: Optional[Callable[[List[Dict[str, Any]], Optional[List[Dict[str, Any]]]], LLMResponse]] = None,
    ):
        load_workspace_env()
        self.api_key = api_key or os.getenv("AI_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or ""
        raw_base = base_url or os.getenv("AI_BASE_URL") or "https://api.deepseek.com"
        self.base_url = raw_base.rstrip("/")
        self.model = model or os.getenv("AI_MODEL_NAME") or "deepseek-flash"
        self.active_model = self.model
        self.mock_responder = mock_responder

    @property
    def endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _build_ssl_context(self) -> ssl.SSLContext:
        try:
            import certifi  # type: ignore
            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            return ssl.create_default_context()

    '''
        同步发送 HTTP POST 请求并解析大模型 JSON 响应的核心方法，
        核心价值在于：不依赖 openai / requests 等第三方库，并且内置了模型不存在时的自动降级重试。
    '''
    def _sync_post_json(self, payload: Dict[str, Any], timeout: float = 90.0) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError(
                "未检测到 AI_API_KEY！请确认项目根目录 `.env` 中已配置 AI_API_KEY（或使用 --mock 运行离线演示）。"
            )
        '''
            构造原生 HTTP POST 请求
        '''
        # 把请求参数字典转成 JSON 字节流
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        '''
            用 Python 标准库构造 POST 请求，指向 self.endpoint（即 .../chat/completions），并带上 OpenAI 兼容协议要求的 Content-Type: application/json 和 Authorization: Bearer <key> 请求头。
        '''
        req = urllib.request.Request(
            self.endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "Enterprise-AI-Demos/1.0",
            },
        )
        # 构建 HTTPS 证书校验上下文（优先用 certifi 证书库，没有就回退到系统默认证书）
        ctx = self._build_ssl_context()
        try:
            # 带超时时间（默认 90 秒）发送请求
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read().decode("utf-8")
                # 把返回的 UTF-8 文本解析成 Python 字典返回
                return json.loads(raw)
        # HTTP 异常捕获与“模型自动降级
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            # 智能降级：如果配置的 deepseek-flash 在当前网关不存在，自动切换 deepseek-chat 重试
            if exc.code in (400, 404) and payload.get("model") != "deepseek-chat":
                lowered = err_body.lower()
                if "model" in lowered and ("not exist" in lowered or "not found" in lowered or "invalid" in lowered):
                    if not DeepSeekClient._fallback_warned:
                        DeepSeekClient._fallback_warned = True
                        print(
                            f"\n⚠️  [模型自适应提示] 当前接口 ({self.base_url}) 返回模型 `{payload.get('model')}` 不可用，"
                            f"已自动无缝切换为 `deepseek-chat` 继续执行！\n",
                            file=sys.stderr,
                        )
                    self.active_model = "deepseek-chat"
                    retry_payload = dict(payload, model="deepseek-chat")
                    return self._sync_post_json(retry_payload, timeout=timeout)
            raise RuntimeError(f"LLM API 请求失败 (HTTP {exc.code}): {err_body}") from exc

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        json_mode: bool = False,
        max_tokens: int = 2048,
    ) -> LLMResponse:
        """异步对话（支持 Tool Calling 与 JSON Mode）"""
        if self.mock_responder is not None:
            await asyncio.sleep(0.05)
            return self.mock_responder(messages, tools)

        payload: Dict[str, Any] = {
            "model": self.active_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        '''
            _sync_post_json 底层用的 urllib 是同步阻塞的，如果直接在 async def 里调用，整个后端服务会卡死几十秒、没法响应其他请求。asyncio.to_thread(...) 会把它丢进后台线程池里跑，主事件循环在等待期间可以继续处理其他并发请求。
        '''
        data = await asyncio.to_thread(self._sync_post_json, payload)
        choice = data["choices"][0]["message"]
        usage = data.get("usage") or {}

        tool_calls: List[ToolCallItem] = []
        for raw_tc in choice.get("tool_calls") or []:
            fn = raw_tc.get("function") or {}
            tool_calls.append(
                ToolCallItem(
                    id=raw_tc.get("id") or f"call_{len(tool_calls)}",
                    name=fn.get("name") or "",
                    arguments_raw=fn.get("arguments") or "{}",
                )
            )

        return LLMResponse(
            content=choice.get("content") or "",
            tool_calls=tool_calls,
            model_used=data.get("model") or self.active_model,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
        )

    async def stream_text(
        self,
        messages: List[Dict[str, Any]],
        temperature: float = 0.3,
        max_tokens: int = 2048,
    ) -> AsyncIterator[str]:
        """真正的 SSE 流式文本生成器（打字机效果）"""
        if self.mock_responder is not None:
            resp = self.mock_responder(messages, None)
            text = resp.content
            chunk_size = 8
            for i in range(0, len(text), chunk_size):
                await asyncio.sleep(0.015)
                yield text[i : i + chunk_size]
            return

        if not self.api_key:
            raise RuntimeError("未检测到 AI_API_KEY！请检查根目录 `.env` 配置。")

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[Optional[str]] = asyncio.Queue()
        error_holder: List[BaseException] = []

        def _worker(model_to_use: str) -> None:
            payload = {
                "model": model_to_use,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": True,
            }
            req = urllib.request.Request(
                self.endpoint,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                method="POST",
                headers={
                    "Content-Type": "application/json",
                    "Accept": "text/event-stream",
                    "Authorization": f"Bearer {self.api_key}",
                    "User-Agent": "Enterprise-AI-Demos/1.0",
                },
            )
            ctx = self._build_ssl_context()
            try:
                with urllib.request.urlopen(req, timeout=90.0, context=ctx) as resp:
                    for raw_line in resp:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line or not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            break
                        try:
                            pkt = json.loads(data_str)
                            delta = pkt["choices"][0].get("delta") or {}
                            piece = delta.get("content")
                            if piece:
                                loop.call_soon_threadsafe(queue.put_nowait, piece)
                        except (KeyError, IndexError, json.JSONDecodeError):
                            continue
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")
                lowered = err_body.lower()
                if exc.code in (400, 404) and model_to_use != "deepseek-chat" and "model" in lowered:
                    if not DeepSeekClient._fallback_warned:
                        DeepSeekClient._fallback_warned = True
                        print(
                            f"\n⚠️  [模型自适应提示] 流式接口检测到 `{model_to_use}` 不可用，已自动切换为 `deepseek-chat`！\n",
                            file=sys.stderr,
                        )
                    self.active_model = "deepseek-chat"
                    _worker("deepseek-chat")
                    return
                error_holder.append(RuntimeError(f"流式请求失败 (HTTP {exc.code}): {err_body}"))
            except BaseException as exc:
                error_holder.append(exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        fut = loop.run_in_executor(None, _worker, self.active_model)
        while True:
            item = await queue.get()
            if item is None:
                break
            yield item
        await fut
        if error_holder:
            raise error_holder[0]
