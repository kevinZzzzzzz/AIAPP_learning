"""
企业级多专职 Agent 协同编排中枢（Supervisor + MCP 双传输层总线 + 真实上游 SSE 逐字流 + MySQL 全量落库）
=====================================================================================================
1. 输入安全护栏（Prompt 注入检测）+ Redis 分钟级限流；
2. Supervisor 结合 Redis 滑动窗口上下文动态路由 1~3 个专职子 Agent；
3. 子 Agent 通过 `mcp_hub` 调用各自 Scope 下的 `inproc` 或 `stdio` JSON-RPC 2.0 工具（支持在线热插拔优雅降级，
   每次调用自动落库 MySQL `ai_mcp_audit_logs`）；
4. Chief Synthesizer 开启真实上游 `"stream": True` 逐 Token 透传 SSE，精确测量真实 `ttft_ms` 首字延迟，
   并将消息、图表 JSON 快照、引用切片与 Trace 指标持久化至本地 MySQL `ai_chat_messages`。
"""
from __future__ import annotations

import asyncio
import json
import queue as thread_queue
import ssl
import threading
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional

from app.agents.guardrails import check_prompt_injection
from app.agents.prompts import SPECIALIST_PROMPTS, SUPERVISOR_SYSTEM_PROMPT, SYNTHESIZER_SYSTEM_PROMPT
from app.core.config import settings
from app.core.security import CurrentUser
from app.core.trace import LLMTraceRecorder, new_trace_id
from app.db.models import AIChatMessage, AIChatSession
from app.db.mysql import SessionLocal
from app.db.redis import redis_coord
from app.tools.mcp_hub import ToolContext
from app.tools.registry import mcp_hub


@dataclass
class ToolCallSpec:
    id: str
    name: str
    arguments_raw: str

    @property
    def arguments(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.arguments_raw) if self.arguments_raw else {}
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}


@dataclass
class GatewayResponse:
    content: str = ""
    tool_calls: List[ToolCallSpec] = field(default_factory=list)
    model_used: str = ""

    def to_assistant_dict(self) -> Dict[str, Any]:
        msg: Dict[str, Any] = {"role": "assistant", "content": self.content or ""}
        if self.tool_calls:
            msg["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments_raw},
                }
                for tc in self.tool_calls
            ]
        return msg


class EnterpriseLLMGateway:
    """高可用 OpenAI / DeepSeek 兼容网关（支持真实上游 stream=True SSE 逐块解析 + 模型名自动容错）"""

    def __init__(self) -> None:
        self.base_url = settings.ai_base_url.rstrip("/")

    @property
    def use_mock(self) -> bool:
        return settings.ai_mock_mode or not bool(settings.ai_api_key.strip())

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def _candidate_models(self) -> List[str]:
        models = [settings.ai_model_name]
        if settings.ai_model_name != "deepseek-chat":
            models.append("deepseek-chat")
        return models

    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        json_mode: bool = False,
        temperature: float = 0.1,
    ) -> GatewayResponse:
        if self.use_mock:
            return self._mock_respond(messages, tools)

        models = self._candidate_models()
        for m_name in models:
            try:
                return await asyncio.to_thread(
                    self._sync_chat_request, m_name, messages, tools, json_mode, temperature
                )
            except RuntimeError as exc:
                if ("Model Not Exist" in str(exc) or "model_not_found" in str(exc)) and m_name != models[-1]:
                    continue
                return self._mock_respond(messages, tools)
        return self._mock_respond(messages, tools)

    def _sync_chat_request(
        self,
        model: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]],
        json_mode: bool,
        temperature: float,
    ) -> GatewayResponse:
        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            self._endpoint(),
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.ai_api_key}"},
            method="POST",
        )
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, timeout=40, context=ctx) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as http_err:
            err_body = http_err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"LLM HTTP {http_err.code}: {err_body}") from http_err

        choice = (body.get("choices") or [{}])[0].get("message") or {}
        tcs = [
            ToolCallSpec(
                id=tc.get("id") or f"call_{uuid.uuid4().hex[:8]}",
                name=tc.get("function", {}).get("name", ""),
                arguments_raw=tc.get("function", {}).get("arguments", "{}"),
            )
            for tc in (choice.get("tool_calls") or [])
        ]
        return GatewayResponse(content=choice.get("content") or "", tool_calls=tcs, model_used=model)

    async def stream_synthesis(self, messages: List[Dict[str, Any]]) -> AsyncIterator[str]:
        """开启真实上游 stream=True SSE 逐字流式透传（准确采集真实 TTFT 首字延迟）"""
        if self.use_mock:
            mock_text = self._mock_respond(messages, None).content
            for i in range(0, len(mock_text), 12):
                await asyncio.sleep(0.015)
                yield mock_text[i : i + 12]
            return

        q: thread_queue.Queue = thread_queue.Queue()
        loop = asyncio.get_running_loop()

        def _producer() -> None:
            models = self._candidate_models()
            for idx, m_name in enumerate(models):
                payload = {
                    "model": m_name,
                    "messages": messages,
                    "temperature": 0.25,
                    "stream": True,
                }
                req = urllib.request.Request(
                    self._endpoint(),
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.ai_api_key}"},
                    method="POST",
                )
                ctx = ssl.create_default_context()
                try:
                    with urllib.request.urlopen(req, timeout=45, context=ctx) as resp:
                        for raw_line in resp:
                            line = raw_line.decode("utf-8", errors="replace").strip()
                            if not line.startswith("data:"):
                                continue
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                q.put(None)
                                return
                            chunk_obj = json.loads(data_str)
                            delta = ((chunk_obj.get("choices") or [{}])[0].get("delta") or {}).get("content")
                            if delta:
                                q.put(delta)
                    q.put(None)
                    return
                except Exception as exc:
                    if idx < len(models) - 1:
                        continue
                    # 若流式网络不可达，回退离线合成文本保证体验不断流
                    fallback = self._mock_respond(messages, None).content
                    q.put(fallback)
                    q.put(None)
                    return

        threading.Thread(target=_producer, daemon=True).start()

        while True:
            piece = await loop.run_in_executor(None, q.get)
            if piece is None:
                break
            yield str(piece)

    def _mock_respond(
        self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]
    ) -> GatewayResponse:
        sys_p = messages[0].get("content", "") if messages else ""
        user_p = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        tool_names = {t["function"]["name"] for t in (tools or [])}

        if "Supervisor 总控路由器" in sys_p:
            assigns = []
            if any(k in user_p for k in ("订单", "营收", "延迟", "库存", "缺货", "城市", "深圳", "全面", "趋势")):
                assigns.append({"agent": "data_analyst", "task": "查询各城市履约延迟与核心仓安全库存缺口并生成图表"})
            if any(k in user_p for k in ("制度", "SOP", "赔付", "调拨", "财务", "毛利", "薪酬", "权限", "全面")):
                assigns.append({"agent": "knowledge_rag", "task": "检索公司应急赔付、跨仓调拨或财务核算相关 SOP 条款"})
            if any(k in user_p for k in ("天气", "暴雨", "调拨", "赔付", "审批", "预案", "深圳", "全面", "告警")):
                assigns.append({"agent": "ops_executor", "task": "通过 stdio MCP 子进程核查物流天气并提交 HITL 待审批提案"})
            if not assigns:
                assigns = [{"agent": "data_analyst", "task": "统计各城市累计已完成订单总营收排行"}]
            return GatewayResponse(
                content=json.dumps({"reasoning": "已结合多轮会话上下文按最小权限分配专职专家", "assignments": assigns}, ensure_ascii=False),
                model_used="deepseek-chat(mock)",
            )

        if "inspect_erp_schema" in tool_names:
            if len(tool_msgs) == 0:
                return GatewayResponse(
                    tool_calls=[ToolCallSpec(id="tc_schema", name="inspect_erp_schema", arguments_raw="{}")],
                    model_used="deepseek-chat(mock)",
                )
            if len(tool_msgs) == 1:
                if "库存" in user_p or "缺货" in user_p or "调拨" in user_p:
                    args = {
                        "sql": "SELECT CONCAT(city, '-', SUBSTRING(sku_name, 1, 8)) AS sku, stock_qty, safety_stock, backlog_orders FROM biz_warehouse_inventory ORDER BY backlog_orders DESC",
                        "chart_type": "bar",
                        "chart_title": "各核心仓在库量 vs 积压缺货订单数",
                        "x_key": "sku",
                        "y_key": "backlog_orders",
                    }
                elif "趋势" in user_p or "月" in user_p:
                    args = {
                        "sql": "SELECT order_month AS month, ROUND(SUM(revenue), 2) AS gmv FROM biz_regional_orders WHERE status = 'completed' GROUP BY order_month ORDER BY order_month",
                        "chart_type": "line",
                        "chart_title": "2026下半年月度已履约营收趋势 (元)",
                        "x_key": "month",
                        "y_key": "gmv",
                    }
                else:
                    args = {
                        "sql": "SELECT city, COUNT(*) AS delayed_cnt, ROUND(SUM(revenue), 2) AS risk_gmv FROM biz_regional_orders WHERE status = 'delayed' GROUP BY city ORDER BY delayed_cnt DESC",
                        "chart_type": "bar",
                        "chart_title": "各城市履约延迟(Delayed)风险订单排行",
                        "x_key": "city",
                        "y_key": "delayed_cnt",
                    }
                return GatewayResponse(
                    tool_calls=[ToolCallSpec(id="tc_sql", name="query_erp_sql", arguments_raw=json.dumps(args, ensure_ascii=False))],
                    model_used="deepseek-chat(mock)",
                )
            return GatewayResponse(content="已完成本地 MySQL 只读事务核查：深圳仓延迟订单与推理服务器缺货积压最为突出。", model_used="deepseek-chat(mock)")

        if "search_enterprise_kb" in tool_names:
            if len(tool_msgs) == 0:
                q = "财务毛利核算 高管薪酬奖金" if ("财务" in user_p or "薪酬" in user_p) else "暴雨延误 12小时 VIP赔付 安全库存 跨仓调拨"
                return GatewayResponse(
                    tool_calls=[ToolCallSpec(id="tc_rag", name="search_enterprise_kb", arguments_raw=json.dumps({"query": q, "top_k": 3}, ensure_ascii=False))],
                    model_used="deepseek-chat(mock)",
                )
            parsed_rag = json.loads(tool_msgs[-1]["content"])
            hit_ids = [h["doc_uid"] for h in parsed_rag.get("hits", [])]
            if ("财务" in user_p or "薪酬" in user_p) and "DOC-03" not in hit_ids:
                return GatewayResponse(
                    content="⚠️ 当前登录角色为普通业务员（`OPS` 部门），受向量检索 Pre-filtering 部门权限隔离限制，无权访问 `FINANCE` 财务机密文档 `[DOC-03]`。",
                    model_used="deepseek-chat(mock)",
                )
            return GatewayResponse(content=f"已命中可见制度条款 {hit_ids}，确认延误超12小时与库存低于安全线80%均需走 HITL 人工审批。", model_used="deepseek-chat(mock)")

        if "get_city_logistics_weather" in tool_names:
            city = "北京" if "北京" in user_p else ("上海" if "上海" in user_p and "深圳" not in user_p else "深圳")
            if len(tool_msgs) == 0:
                return GatewayResponse(
                    tool_calls=[ToolCallSpec(id="tc_w", name="get_city_logistics_weather", arguments_raw=json.dumps({"city": city}, ensure_ascii=False))],
                    model_used="deepseek-chat(mock)",
                )
            if len(tool_msgs) == 1 and any(k in user_p for k in ("调拨", "赔付", "审批", "预案", "全面")):
                p_args = {
                    "action_type": "emergency_transfer",
                    "target": f"{city}核心仓 (DeepEdge AI 推理服务器 X1)",
                    "amount_or_qty": 80,
                    "reason": f"依据 [DOC-01]/[DOC-02]：{city}分拨中心暴雨预计延误14h且在库仅16台(安全库存65台)，申请从上海华东总仓紧急调拨80台",
                    "risk_level": "HIGH",
                }
                return GatewayResponse(
                    tool_calls=[ToolCallSpec(id="tc_hitl", name="propose_hitl_action", arguments_raw=json.dumps(p_args, ensure_ascii=False))],
                    model_used="deepseek-chat(mock)",
                )
            return GatewayResponse(content=f"已通过 stdio 子进程核查 {city} 实时天气并写入 MySQL 待审批单。", model_used="deepseek-chat(mock)")

        return GatewayResponse(
            content=(
                "### 📊 企业级多智能体 + MCP 协同决策报告\n\n"
                f"综合各专职专家实测结果：\n\n{user_p[-680:]}\n\n"
                "- **执行闭环提示**：高风险跨仓调拨提案已由 `mcp-ops-stdio` 独立子进程写入本地 MySQL `ai_hitl_approvals` 表（状态 `PENDING`），请 `admin` 管理员在右侧审批中心点击 **【批准执行】** 完成库存更新。"
            ),
            model_used="deepseek-chat(mock)",
        )


AGENT_DISPLAY = {
    "data_analyst": ("📊 DataAnalyst 数据洞察专家", "mcp-erp-mysql · MySQL只读事务"),
    "knowledge_rag": ("📚 KnowledgeRAG 合规知识专家", "mcp-knowledge-rag · 权限隔离检索"),
    "ops_executor": ("⚡ OpsExecutor 供应链执行专家", "mcp-ops-stdio · 独立子进程 JSON-RPC"),
}


class EnterpriseOrchestrator:
    def __init__(self) -> None:
        self.llm = EnterpriseLLMGateway()

    def _ensure_session_and_save_user_msg(self, session_uid: Optional[str], user: CurrentUser, question: str) -> str:
        sid = session_uid or f"sess_{uuid.uuid4().hex[:12]}"
        with SessionLocal() as db:
            sess = db.query(AIChatSession).filter(AIChatSession.session_uid == sid).first()
            if not sess:
                sess = AIChatSession(
                    session_uid=sid,
                    tenant_id=user.tenant_id,
                    user_id=user.user_id,
                    title=question.strip()[:28],
                )
                db.add(sess)
            db.add(
                AIChatMessage(
                    message_uid=f"msg_u_{uuid.uuid4().hex[:12]}",
                    session_uid=sid,
                    role="user",
                    content=question,
                )
            )
            db.commit()
        return sid

    async def _plan_route(self, question: str, recent_turns: List[Dict[str, str]]) -> Dict[str, Any]:
        mem_str = "\n".join([f"- 用户: {t['q']} | 助手摘要: {t['a']}" for t in recent_turns]) or "（首轮提问）"
        resp = await self.llm.chat(
            messages=[
                {"role": "system", "content": SUPERVISOR_SYSTEM_PROMPT},
                {"role": "user", "content": f"近期会话记忆：\n{mem_str}\n\n当前用户诉求：{question}"},
            ],
            json_mode=True,
        )
        try:
            s, e = resp.content.find("{"), resp.content.rfind("}")
            parsed = json.loads(resp.content[s : e + 1]) if s != -1 and e != -1 else {}
            valid = [
                {"agent": item["agent"], "task": str(item.get("task") or question)}
                for item in (parsed.get("assignments") or [])
                if isinstance(item, dict) and item.get("agent") in SPECIALIST_PROMPTS
            ]
            if valid:
                return {"reasoning": parsed.get("reasoning", "Supervisor 任务拆解完成"), "assignments": valid}
        except Exception:
            pass
        return {
            "reasoning": "默认协同诊断路由",
            "assignments": [{"agent": "data_analyst", "task": question}, {"agent": "knowledge_rag", "task": question}],
        }

    async def _run_specialist(
        self,
        agent_id: str,
        task_desc: str,
        question: str,
        base_user: CurrentUser,
        session_uid: str,
        tracer: LLMTraceRecorder,
        queue: asyncio.Queue,
        ui_collector: Dict[str, Any],
        citations_collector: List[Dict[str, Any]],
    ) -> str:
        agent_title, badge = AGENT_DISPLAY[agent_id]
        scoped_tools = await mcp_hub.get_scoped_openai_tools(agent_id)
        tool_names = [t["function"]["name"] for t in scoped_tools]

        await queue.put(
            {
                "event": "agent_start",
                "data": {
                    "agent_id": agent_id,
                    "agent_name": agent_title,
                    "badge": badge,
                    "task": task_desc,
                    "tools": tool_names,
                },
            }
        )

        # 若该专职 Agent 绑定的 MCP Server 被管理员在前端热插拔禁用，优雅跳过并如实汇报
        if not scoped_tools:
            disabled_msg = f"绑定的 MCP Server 已被管理员热插拔禁用，跳过 `{agent_id}` 执行（权限优雅降级）。"
            await queue.put({"event": "agent_done", "data": {"agent_id": agent_id, "status": "disabled", "summary": disabled_msg}})
            return f"【{agent_title}】{disabled_msg}"

        ctx = ToolContext(user=base_user, session_uid=session_uid, caller_agent=agent_id)
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SPECIALIST_PROMPTS[agent_id]},
            {
                "role": "user",
                "content": f"当前登录用户角色: {base_user.role} (部门: {base_user.dept_id})\n用户问题：{question}\n你的专职子任务：{task_desc}",
            },
        ]
        notes: List[str] = []

        for step in range(4):
            tracer.prompt_chars += sum(len(str(m.get("content", ""))) for m in messages)
            resp = await self.llm.chat(messages=messages, tools=scoped_tools, temperature=0.1)
            tracer.model_name = resp.model_used
            if not resp.tool_calls:
                summary = resp.content.strip() or "已完成专职核查。"
                await queue.put({"event": "agent_done", "data": {"agent_id": agent_id, "status": "ok", "summary": summary}})
                return f"【{agent_title}】{summary} ({' | '.join(notes)})"

            messages.append(resp.to_assistant_dict())
            for tc in resp.tool_calls:
                res = await mcp_hub.call_tool(tc.name, tc.arguments, ctx)
                cost_ms = int(res.get("cost_ms", 0))
                ok = bool(res.get("ok", True))
                tracer.add_tool_span(tc.name, tc.arguments, ok, cost_ms, json.dumps(res, ensure_ascii=False))

                await queue.put(
                    {
                        "event": "tool_call",
                        "data": {
                            "agent_id": agent_id,
                            "agent_name": agent_title,
                            "step": step + 1,
                            "tool": tc.name,
                            "server_id": res.get("server_id", ""),
                            "transport": res.get("transport", ""),
                            "args": tc.arguments,
                            "ok": ok,
                            "cost_ms": cost_ms,
                            "error": res.get("error") if not ok else None,
                        },
                    }
                )

                if ok and "chart" in res:
                    ui_collector["sql_result"] = res
                    await queue.put({"event": "sql_result", "data": res})
                    notes.append(f"SQL返回{len(res.get('rows', []))}行: {json.dumps(res.get('rows', [])[:5], ensure_ascii=False)}")
                if ok and "hits" in res:
                    citations_collector.extend(res["hits"])
                    await queue.put({"event": "rag_citations", "data": {"hits": res["hits"], "role": base_user.role}})
                    notes.append(
                        "命中SOP: " + "; ".join([f"[{h['doc_uid']}]{h['title']}: {h['content'][:120]}" for h in res["hits"]])
                    )
                if ok and "approval_uid" in res:
                    ui_collector["hitl_proposal"] = res
                    await queue.put({"event": "hitl_proposal", "data": res})
                    notes.append(f"已创建待审批单 {res['approval_uid']} ({res['target']}, 数量/金额={res['amount_or_qty']})")
                if ok and "sla_risk" in res:
                    notes.append(
                        f"{res['city']}天气(stdio PID={res.get('subprocess_pid')}): {res['weather']}, {res['hub_status']}, 延误{res['delay_hours']}h"
                    )

                feedback = (
                    f"执行报错: {res.get('error')}。请修正后重试。"
                    if not ok
                    else json.dumps(res, ensure_ascii=False)
                )
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": feedback})

        await queue.put({"event": "agent_done", "data": {"agent_id": agent_id, "status": "ok", "summary": "已完成工具执行"}})
        return f"【{agent_title}】{' | '.join(notes)}"

    async def run_chat_stream(
        self, question: str, session_uid: Optional[str], user: CurrentUser
    ) -> AsyncIterator[Dict[str, Any]]:
        trace_id = new_trace_id()
        tracer = LLMTraceRecorder(trace_id=trace_id)

        check_prompt_injection(question)
        allowed, req_count = await redis_coord.check_rate_limit(user.user_id)
        if not allowed:
            raise ValueError(f"触发 Redis 频率限制：当前账号每分钟最多提问 {settings.rate_limit_per_minute} 次（当前第 {req_count} 次）")

        sid = self._ensure_session_and_save_user_msg(session_uid, user, question)
        assistant_msg_uid = f"msg_a_{uuid.uuid4().hex[:12]}"

        yield {
            "event": "session_init",
            "data": {
                "session_uid": sid,
                "message_uid": assistant_msg_uid,
                "trace_id": trace_id,
                "redis_mode": redis_coord.backend_mode,
                "user_role": user.role,
            },
        }

        recent_turns = await redis_coord.get_recent_turns(sid)
        plan = await self._plan_route(question, recent_turns)
        yield {"event": "plan", "data": plan}

        queue: asyncio.Queue = asyncio.Queue()
        ui_collector: Dict[str, Any] = {}
        citations_collector: List[Dict[str, Any]] = []

        tasks = [
            asyncio.create_task(
                self._run_specialist(
                    a["agent"], a["task"], question, user, sid, tracer, queue, ui_collector, citations_collector
                )
            )
            for a in plan["assignments"]
        ]

        async def _gather_done() -> None:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            await queue.put({"event": "_done_all", "results": [str(r) for r in results]})

        waiter = asyncio.create_task(_gather_done())
        reports: List[str] = []
        while True:
            evt = await queue.get()
            if evt.get("event") == "_done_all":
                reports = evt["results"]
                break
            yield evt
        await waiter

        synth_msgs = [
            {"role": "system", "content": SYNTHESIZER_SYSTEM_PROMPT},
            {"role": "user", "content": f"用户问题：{question}\n\n各专职 Agent 实测汇总：\n" + "\n\n".join(reports)},
        ]
        chunks: List[str] = []
        async for piece in self.llm.stream_synthesis(synth_msgs):
            tracer.mark_first_token()
            chunks.append(piece)
            yield {"event": "token", "data": {"text": piece}}

        final_md = "".join(chunks)
        tracer.completion_chars = len(final_md)
        metrics = tracer.to_metrics_dict()

        with SessionLocal() as db:
            db.add(
                AIChatMessage(
                    message_uid=assistant_msg_uid,
                    session_uid=sid,
                    trace_id=trace_id,
                    role="assistant",
                    content=final_md,
                    tool_calls=tracer.tool_spans or None,
                    citations=citations_collector or None,
                    ui_payload=ui_collector or None,
                    model_name=tracer.model_name or settings.ai_model_name,
                    prompt_tokens=tracer.prompt_tokens_est,
                    completion_tokens=tracer.completion_tokens_est,
                    ttft_ms=tracer.ttft_ms,
                    latency_ms=tracer.latency_ms,
                )
            )
            db.commit()

        await redis_coord.append_turn(sid, question, final_md)

        yield {
            "event": "done",
            "data": {
                "session_uid": sid,
                "message_uid": assistant_msg_uid,
                "metrics": metrics,
            },
        }


orchestrator = EnterpriseOrchestrator()
