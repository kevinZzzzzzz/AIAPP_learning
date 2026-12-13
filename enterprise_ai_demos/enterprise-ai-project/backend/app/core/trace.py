"""
全链路可观测性与大模型遥测埋点（Request-ID / TTFT 首字延迟 / Token 统计）
=========================================================================
基于 `contextvars` 实现协程安全的 `trace_id` 透传；生产环境中可在此处一键对接 Langfuse / OpenTelemetry SDK。
"""
from __future__ import annotations

import contextvars
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

trace_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="")


def new_trace_id() -> str:
    tid = f"trc_{uuid.uuid4().hex[:16]}"
    trace_id_ctx.set(tid)
    return tid


def get_trace_id() -> str:
    return trace_id_ctx.get() or new_trace_id()


@dataclass
class LLMTraceRecorder:
    """记录单次对话请求的端到端耗时、首字响应时间（TTFT）、工具调用轨迹与估算 Token 消耗"""

    trace_id: str = field(default_factory=get_trace_id)
    start_ts: float = field(default_factory=time.perf_counter)
    first_token_ts: Optional[float] = None
    prompt_chars: int = 0
    completion_chars: int = 0
    model_name: str = ""
    tool_spans: List[Dict[str, Any]] = field(default_factory=list)

    def mark_first_token(self) -> None:
        if self.first_token_ts is None:
            self.first_token_ts = time.perf_counter()

    def add_tool_span(self, tool_name: str, args: Dict[str, Any], ok: bool, cost_ms: int, preview: str = "") -> None:
        self.tool_spans.append(
            {
                "tool": tool_name,
                "args": args,
                "ok": ok,
                "cost_ms": cost_ms,
                "preview": preview[:160],
            }
        )

    @property
    def latency_ms(self) -> int:
        return int((time.perf_counter() - self.start_ts) * 1000)

    @property
    def ttft_ms(self) -> int:
        if self.first_token_ts is None:
            return self.latency_ms
        return int((self.first_token_ts - self.start_ts) * 1000)

    @property
    def prompt_tokens_est(self) -> int:
        return max(1, int(self.prompt_chars * 0.65))

    @property
    def completion_tokens_est(self) -> int:
        return max(1, int(self.completion_chars * 0.65))

    def to_metrics_dict(self) -> Dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "model": self.model_name,
            "ttft_ms": self.ttft_ms,
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens_est,
            "completion_tokens": self.completion_tokens_est,
            "total_tokens": self.prompt_tokens_est + self.completion_tokens_est,
            "tool_count": len(self.tool_spans),
        }
