"""
项目二：OpsMind —— 企业级混合检索 RAG + 业务动作执行智能客服工作台
========================================================================
核心技术栈与工业级特性：
1. 适配 DeepSeek 的零外部依赖 Hybrid Search（混合检索）：
   - DeepSeek API 不提供 `/embeddings` 端点，本项目内置纯 Python 实现的
     **BM25 稀疏检索 + 字符 N-gram TF-IDF 稠密向量检索 + RRF（倒数排名融合）重排**！
   - 支持在网页端实时新增自定义制度文档，秒级切片入库即可被检索命中。
2. Agentic RAG + 真实业务系统写库闭环：
   - 不只是“读文档回答”，`deepseek-flash` 会自主串联：
     检索公司 SOP 政策 (`search_sop_knowledge`) → 查询订单详情 (`get_order_detail`)
     → 核算价保差价/质保资格 → 自动写入 SQLite 售后工单表 (`create_support_ticket`)！
3. 严格引用溯源：强制标注 `[Doc#]` 来源角标，并在前端高亮展示命中的原文切片与融合得分。

运行方式（前后端分离架构）：
- 启动后端 API + SSE 服务:  python3 backend/app.py          (默认监听 http://127.0.0.1:8002)
- 终端命令行全流程实测  :  python3 backend/app.py --cli    (直接调用 .env 中的 deepseek-flash)
- 启动独立 React 前端   :  cd frontend && pnpm dev         (访问 http://localhost:8882)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

# 当前文件位于 <project>/backend/app.py，向上两级即为 enterprise_ai_demos 根目录（用于加载共享 common 包）
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR.parent.parent))

from common import DeepSeekClient, LLMResponse, MiniApp, ToolCallItem  # noqa: E402

# 客服订单与售后工单 SQLite 数据库文件存放在 backend 目录下
OPS_DB_PATH = BASE_DIR / "opsmind_desk.db"


# ======================== 1. 企业 SOP 知识库语料与混合检索引擎 ========================

INITIAL_SOP_DOCS = [
    {
        "doc_id": "SOP-01",
        "title": "退换货与15天价保退差价管理规范",
        "content": (
            "【7天无理由退货】硬件类商品自签收次日起7天内完好无损可申请无理由退货；企业云订阅/API年卡类虚拟商品一旦激活使用不支持无理由退货，未激活可在7天内全额退订。\n"
            "【15天价保退差价规则】自订单支付之日起15个自然日内（含第15天），若同一商品在官方商城的现价低于用户订单实付单价，用户可申请价保退差价。"
            "差价计算公式：(订单实付单价 - 当前商城现价) × 购买数量。VIP黑金会员价保期自动延长至30天！超过价保期的订单不支持退差价。"
        ),
    },
    {
        "doc_id": "SOP-02",
        "title": "硬件质保与极速换新服务手册",
        "content": (
            "【1年只换不修质保】DeepEdge AI 推理盒子与 NeuralMic 降噪麦均享受自购买日起 365 天内非人为硬件质量故障“只换不修”服务。\n"
            "【常见故障自检】若推理盒子指示灯呈红色闪烁，通常为散热风道堵塞或固件版本过旧，建议先长按 Reset 键 5 秒重启；若仍无法恢复，客服可直接创建类型"
            "为 `hardware_replace` 的极速换新工单，顺丰上门取旧换新。"
        ),
    },
    {
        "doc_id": "SOP-03",
        "title": "VIP会员等级权益与专属SLA承诺",
        "content": (
            "【会员分级】累计消费满 10,000 元升级为 VIP黑金会员；满 3,000 元为 Gold黄金会员。\n"
            "【VIP黑金专属权益】1) 价保周期由常规 15 天延长至 30 天；2) 工单自动标记为 P0 最高优先级，承诺 15 分钟内技术专家响应；"
            "3) 每年赠送 2 次免费上门驻场部署指导。"
        ),
    },
    {
        "doc_id": "SOP-04",
        "title": "企业API并发限流与增值税专用发票开具指南",
        "content": (
            "【API限流标准】标准版企业API年卡默认并发上限为 120 RPM / 60,000 TPM；如需临时扩容大促峰值，可提交 `quota_upgrade` 工单免费申请7天双倍弹性配额。\n"
            "【发票开具】订单完成后可在控制台申请电子增值税专用发票，需提供企业名称、纳税人识别号，财务将在 2 个工作日内开具发送至绑定邮箱。"
        ),
    },
]


def tokenize_mixed(text: str) -> List[str]:
    """中英文混合分词：提取英文/数字词元 + 中文单字与双字词（Bi-gram），兼顾召回率与精度"""
    lowered = text.lower()
    en_tokens = re.findall(r"[a-z0-9_]+", lowered)
    zh_seqs = re.findall(r"[\u4e00-\u9fff]+", lowered)
    zh_tokens: List[str] = []
    for seq in zh_seqs:
        zh_tokens.extend(list(seq))
        for i in range(len(seq) - 1):
            zh_tokens.append(seq[i : i + 2])
    return en_tokens + zh_tokens


class HybridRAGEngine:
    """BM25 + N-gram TF-IDF 余弦相似度 + RRF 倒数排名融合检索器"""

    def __init__(self) -> None:
        self.chunks: List[Dict[str, Any]] = []
        self.doc_tokens: List[List[str]] = []
        self.df: Counter[str] = Counter()
        self.avg_dl: float = 1.0
        self.tfidf_vecs: List[Dict[str, float]] = []

    def add_document(self, doc_id: str, title: str, content: str) -> int:
        # 按自然段切片，保留标题上下文
        paragraphs = [p.strip() for p in content.split("\n") if p.strip()]
        added = 0
        for idx, para in enumerate(paragraphs):
            cid = f"{doc_id}#P{idx + 1}"
            full_text = f"《{title}》 {para}"
            self.chunks.append({"chunk_id": cid, "doc_id": doc_id, "title": title, "content": para, "full": full_text})
            added += 1
        self._rebuild_index()
        return added

    def _rebuild_index(self) -> None:
        """重新计算全量切片的 BM25 词频/文档频率统计量及 L2 归一化的 Bi-gram TF-IDF 稠密特征向量"""
        self.doc_tokens = [tokenize_mixed(c["full"]) for c in self.chunks]
        self.df = Counter()
        for toks in self.doc_tokens:
            for t in set(toks):
                self.df[t] += 1
        total_len = sum(len(t) for t in self.doc_tokens)
        self.avg_dl = total_len / max(len(self.doc_tokens), 1)

        n_docs = len(self.chunks)
        self.tfidf_vecs = []
        for toks in self.doc_tokens:
            tf = Counter(toks)
            vec: Dict[str, float] = {}
            norm_sq = 0.0
            for term, cnt in tf.items():
                # 平滑 IDF + 对数词频权重，降低高频虚词干扰
                idf = math.log((n_docs + 1) / (self.df[term] + 0.5)) + 1.0
                w = (1 + math.log(cnt)) * idf
                vec[term] = w
                norm_sq += w * w
            norm = math.sqrt(norm_sq) or 1.0
            self.tfidf_vecs.append({k: v / norm for k, v in vec.items()})

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        if not self.chunks:
            return []
        q_tokens = tokenize_mixed(query)
        if not q_tokens:
            return []

        n_docs = len(self.chunks)
        # 1. BM25 打分
        k1, b = 1.5, 0.75
        bm25_scores: List[Tuple[int, float]] = []
        for i, d_toks in enumerate(self.doc_tokens):
            tf = Counter(d_toks)
            dl = len(d_toks)
            score = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                df_t = self.df[qt]
                idf = math.log(1 + (n_docs - df_t + 0.5) / (df_t + 0.5))
                freq = tf[qt]
                score += idf * (freq * (k1 + 1)) / (freq + k1 * (1 - b + b * dl / self.avg_dl))
            bm25_scores.append((i, score))

        # 2. TF-IDF 向量余弦相似度
        q_tf = Counter(q_tokens)
        q_vec: Dict[str, float] = {}
        q_norm_sq = 0.0
        for term, cnt in q_tf.items():
            idf = math.log((n_docs + 1) / (self.df.get(term, 0) + 0.5)) + 1.0
            w = (1 + math.log(cnt)) * idf
            q_vec[term] = w
            q_norm_sq += w * w
        q_norm = math.sqrt(q_norm_sq) or 1.0
        q_vec = {k: v / q_norm for k, v in q_vec.items()}

        vec_scores: List[Tuple[int, float]] = []
        for i, d_vec in enumerate(self.tfidf_vecs):
            cos = sum(w * d_vec.get(term, 0.0) for term, w in q_vec.items())
            vec_scores.append((i, cos))

        # 3. RRF（Reciprocal Rank Fusion）融合重排
        bm25_rank = {idx: rank for rank, (idx, _) in enumerate(sorted(bm25_scores, key=lambda x: x[1], reverse=True))}
        vec_rank = {idx: rank for rank, (idx, _) in enumerate(sorted(vec_scores, key=lambda x: x[1], reverse=True))}
        bm25_map = dict(bm25_scores)
        vec_map = dict(vec_scores)

        fused = []
        for idx in range(n_docs):
            rrf = 1.0 / (60 + bm25_rank[idx]) + 1.0 / (60 + vec_rank[idx])
            fused.append((idx, rrf, bm25_map[idx], vec_map[idx]))
        fused.sort(key=lambda x: (x[1], x[2] + x[3]), reverse=True)

        results = []
        for idx, rrf, b_s, v_s in fused[:top_k]:
            item = dict(self.chunks[idx])
            item["rrf_score"] = round(rrf, 4)
            item["bm25_score"] = round(b_s, 3)
            item["cosine_score"] = round(v_s, 3)
            results.append(item)
        return results


# ======================== 2. 初始化订单与工单业务数据库 ========================

def init_ops_db(db_path: Path = OPS_DB_PATH) -> None:
    conn = sqlite3.connect(str(db_path))
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS customer_orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT NOT NULL,
            vip_tier TEXT NOT NULL,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            paid_unit_price REAL NOT NULL,
            current_mall_price REAL NOT NULL,
            order_date TEXT NOT NULL,
            days_since_order INTEGER NOT NULL,
            activated INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS support_tickets (
            ticket_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            ticket_type TEXT NOT NULL,    -- price_protect / hardware_replace / refund / quota_upgrade
            priority TEXT NOT NULL,       -- P0 / P1 / P2
            refund_amount REAL NOT NULL,
            summary TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        """
    )
    cur.execute("SELECT COUNT(*) FROM customer_orders")
    if cur.fetchone()[0] == 0:
        sample_orders = [
            ("ORD-20261129", "张伟", "Gold黄金会员", "DeepEdge AI 推理盒子 Pro", "硬件", 2, 4999.0, 4599.0, "2026-11-29", 3, 1),
            ("ORD-20261110", "王哲", "VIP黑金会员", "DeepEdge AI 推理盒子 Pro", "硬件", 1, 4999.0, 4599.0, "2026-11-10", 22, 1),
            ("ORD-20261005", "李娜", "普通会员", "NeuralMic 智能会议降噪麦", "硬件", 1, 899.0, 799.0, "2026-10-05", 58, 1),
            ("ORD-20261130", "陈默", "VIP黑金会员", "CloudToken 企业API年卡", "企业云订阅", 1, 12800.0, 12800.0, "2026-11-30", 2, 0),
        ]
        cur.executemany("INSERT INTO customer_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", sample_orders)
        conn.commit()
    conn.close()


def query_order_db(order_id: str) -> Dict[str, Any]:
    conn = sqlite3.connect(str(OPS_DB_PATH))
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM customer_orders WHERE UPPER(order_id) = UPPER(?)", (order_id.strip(),)).fetchone()
    conn.close()
    if not row:
        return {"found": False, "message": f"未找到订单号 {order_id}，请核对订单号是否正确。"}
    return {"found": True, "order": dict(row)}


def create_ticket_db(
    order_id: str,
    ticket_type: str,
    priority: str,
    refund_amount: float,
    summary: str,
) -> Dict[str, Any]:
    conn = sqlite3.connect(str(OPS_DB_PATH))
    cur = conn.cursor()
    count = cur.execute("SELECT COUNT(*) FROM support_tickets").fetchone()[0]
    ticket_id = f"TK-{datetime.now().strftime('%m%d')}-{count + 101}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cur.execute(
        "INSERT INTO support_tickets VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (ticket_id, order_id.upper(), ticket_type, priority, round(float(refund_amount), 2), summary, "已受理待执行", now_str),
    )
    conn.commit()
    conn.close()
    return {
        "ok": True,
        "ticket_id": ticket_id,
        "order_id": order_id.upper(),
        "ticket_type": ticket_type,
        "priority": priority,
        "refund_amount": round(float(refund_amount), 2),
        "summary": summary,
        "created_at": now_str,
    }


def list_all_state() -> Dict[str, Any]:
    conn = sqlite3.connect(str(OPS_DB_PATH))
    conn.row_factory = sqlite3.Row
    orders = [dict(r) for r in conn.execute("SELECT * FROM customer_orders").fetchall()]
    tickets = [dict(r) for r in conn.execute("SELECT * FROM support_tickets ORDER BY rowid DESC").fetchall()]
    conn.close()
    return {"orders": orders, "tickets": tickets}


# ======================== 3. OpsMind 智能客服 Agent ========================

OPS_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_sop_knowledge",
            "description": "使用 BM25+向量混合检索引擎搜索企业售后政策、VIP会员权益、硬件故障自检、API限流与发票等官方 SOP 文档。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索关键词或问题短语，如 '价保退差价规则 VIP黑金'"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_detail",
            "description": "根据订单号（如 ORD-20261129）查询客户等级、购买商品、购买数量、实付单价、当前商城现价、距今天数及是否已激活。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "订单编号，例如 ORD-20261129"}
                },
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_support_ticket",
            "description": "当核实订单符合公司 SOP 政策且用户希望办理业务（退差价、硬件换新、未激活退订、扩容）时，正式创建售后工单写入数据库。",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string", "description": "关联订单号"},
                    "ticket_type": {
                        "type": "string",
                        "enum": ["price_protect", "hardware_replace", "refund", "quota_upgrade"],
                        "description": "工单类型",
                    },
                    "priority": {
                        "type": "string",
                        "enum": ["P0", "P1", "P2"],
                        "description": "优先级：VIP黑金会员必须设为 P0，其余常规为 P1/P2",
                    },
                    "refund_amount": {
                        "type": "number",
                        "description": "涉及退款或退差价的总金额（元），不涉及金额填 0",
                    },
                    "summary": {"type": "string", "description": "工单处理摘要说明"},
                },
                "required": ["order_id", "ticket_type", "priority", "refund_amount", "summary"],
            },
        },
    },
]

OPS_SYSTEM_PROMPT = """你是 OpsMind 企业级智能客户成功专家（融合 Hybrid-RAG 知识库与业务工单执行能力）。
当前系统日期为 2026-12-02。

必须遵守的 SOP 铁律：
1. 回答任何公司规则/售后资格问题前，**必须先调用 `search_sop_knowledge`** 查阅政策原文，严禁凭空猜测！
2. 当用户提到具体订单号时，**必须调用 `get_order_detail`** 获取订单实付单价、购买数量、距今天数、客户 VIP 等级与激活状态。
   - 注意核对细节：普通/黄金会员价保期 15 天，而 **VIP黑金会员价保期延长至 30 天**，且黑金会员建工单必须标为 `P0`！
   - 退差价总额 = `(paid_unit_price - current_mall_price) * quantity`。
3. 只有在核实**确实符合政策条件**且用户要求办理/提交申请时，才调用 `create_support_ticket` 创建工单；如果不符合政策（例如普通会员买了 58 天想退差价），严禁建退差价工单，而应礼貌引用规则解释原因！
4. 最终回复用户时，必须在相关政策依据处标注引用角标（如 `[SOP-01#P2]`），若有新建工单需清晰展示工单号、金额与处理时效。
"""


def _build_ops_mock():
    def responder(messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]]) -> LLMResponse:
        user_q = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        ord_match = re.search(r"ORD-\d+", user_q, re.IGNORECASE)
        oid = ord_match.group(0).upper() if ord_match else "ORD-20261129"

        if tools and len(tool_msgs) == 0:
            return LLMResponse(
                tool_calls=[
                    ToolCallItem(id="c1", name="search_sop_knowledge", arguments_raw=json.dumps({"query": user_q}, ensure_ascii=False)),
                    ToolCallItem(id="c2", name="get_order_detail", arguments_raw=json.dumps({"order_id": oid})),
                ],
                model_used="deepseek-flash(mock)",
            )
        if tools and len(tool_msgs) == 2:
            order_info = json.loads(tool_msgs[1]["content"]).get("order", {})
            days = order_info.get("days_since_order", 99)
            vip = order_info.get("vip_tier", "")
            max_days = 30 if "黑金" in vip else 15
            diff = (order_info.get("paid_unit_price", 0) - order_info.get("current_mall_price", 0)) * order_info.get("quantity", 1)
            if days <= max_days and diff > 0:
                t_args = {
                    "order_id": oid,
                    "ticket_type": "price_protect",
                    "priority": "P0" if "黑金" in vip else "P1",
                    "refund_amount": diff,
                    "summary": f"{vip}价保退差价核准：({order_info['paid_unit_price']}-{order_info['current_mall_price']})*{order_info['quantity']}={diff}元",
                }
                return LLMResponse(
                    tool_calls=[ToolCallItem(id="c3", name="create_support_ticket", arguments_raw=json.dumps(t_args, ensure_ascii=False))],
                    model_used="deepseek-flash(mock)",
                )
        last_tool = tool_msgs[-1]["content"] if tool_msgs else ""
        return LLMResponse(
            content=(
                f"已为您完成核查与办理（依据条款 `[SOP-01#P2]`、`[SOP-03#P2]`）：\n\n"
                f"- **核查详情与工单回执**：`{last_tool[:220]}`\n"
                f"- 差价款项将原路退回您的支付账户，感谢您的支持！"
            ),
            model_used="deepseek-flash(mock)",
        )
    return responder


class OpsMindWorkspace:
    def __init__(self, use_mock: bool = False):
        init_ops_db()
        self.rag = HybridRAGEngine()
        for doc in INITIAL_SOP_DOCS:
            self.rag.add_document(doc["doc_id"], doc["title"], doc["content"])
        self.client = DeepSeekClient(mock_responder=_build_ops_mock() if use_mock else None)

    async def handle_chat_stream(self, user_message: str) -> AsyncIterator[Dict[str, Any]]:
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": OPS_SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]

        for round_idx in range(5):
            resp = await self.client.chat(messages=messages, tools=OPS_TOOLS, temperature=0.1)
            if not resp.tool_calls:
                if resp.content:
                    for i in range(0, len(resp.content), 16):
                        await asyncio.sleep(0.01)
                        yield {"event": "token", "data": {"text": resp.content[i : i + 16]}}
                yield {"event": "done", "data": {"model": resp.model_used, "state": list_all_state()}}
                return

            messages.append(resp.to_assistant_message())

            for tc in resp.tool_calls:
                args = tc.arguments
                if tc.name == "search_sop_knowledge":
                    q = args.get("query", user_message)
                    hits = self.rag.search(q, top_k=4)
                    yield {"event": "rag_hits", "data": {"query": q, "hits": hits}}
                    formatted = "\n\n".join(
                        f"[{h['chunk_id']}] 《{h['title']}》 (RRF={h['rrf_score']}, BM25={h['bm25_score']}):\n{h['content']}"
                        for h in hits
                    )
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": formatted or "未检索到相关条款"})

                elif tc.name == "get_order_detail":
                    oid = args.get("order_id", "")
                    order_res = query_order_db(oid)
                    yield {"event": "tool_call", "data": {"tool": "get_order_detail", "args": args, "result": order_res}}
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(order_res, ensure_ascii=False)})

                elif tc.name == "create_support_ticket":
                    tk_res = create_ticket_db(
                        order_id=args.get("order_id", "UNKNOWN"),
                        ticket_type=args.get("ticket_type", "price_protect"),
                        priority=args.get("priority", "P1"),
                        refund_amount=float(args.get("refund_amount", 0)),
                        summary=args.get("summary", ""),
                    )
                    yield {"event": "ticket_created", "data": tk_res}
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(tk_res, ensure_ascii=False)})

                else:
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": f"未知工具 {tc.name}"})

        # 如果工具循环达到上限但尚未做最终回复，流式生成总结
        async for piece in self.client.stream_text(messages, temperature=0.2):
            yield {"event": "token", "data": {"text": piece}}
        yield {"event": "done", "data": {"model": self.client.active_model, "state": list_all_state()}}


# ======================== 4. 前后端分离 API 服务挂载（纯后端接口层） ========================

BACKEND_STATUS_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8" /><title>OpsMind · Backend API Server</title>
<style>
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #090d16; color: #f3f4f6; display: flex; align-items: center; justify-content: center; min-height: 100vh; }
  .box { max-width: 640px; background: #111827; border: 1px solid #374151; border-radius: 14px; padding: 28px 32px; line-height: 1.7; }
  code { background: #090d16; color: #22d3ee; padding: 2px 7px; border-radius: 5px; }
  a { color: #a78bfa; }
</style></head>
<body><div class="box">
  <h2>🎧 OpsMind 混合检索 RAG 后端 API 服务运行中 (Port 8002)</h2>
  <p>当前工程已完成<b>前后端分离</b>，前端采用 <code>kevinzzz-cli (react-ts-vite)</code> 构建。</p>
  <ul>
    <li><code>GET  /api/state</code> —— 获取订单表、实时售后工单表及知识切片统计</li>
    <li><code>POST /api/add_doc</code> —— 在线热更新 SOP 制度文档并秒级重建混合索引</li>
    <li><code>POST /api/chat_stream</code> —— Hybrid-RAG 检索 + 核单算差价 + 自动落库建单 SSE 流式端点</li>
  </ul>
  <p>👉 请启动前端开发服务器访问完整客服工作台：<a href="http://localhost:8882" target="_blank">http://localhost:8882</a></p>
</div></body></html>
"""


def build_web_app(use_mock: bool = False) -> MiniApp:
    """构建前后端分离的 OpsMind 后端实例（保留全部原有接口契约与数据结构不变）"""
    ws = OpsMindWorkspace(use_mock=use_mock)
    app = MiniApp("OpsMind 混合检索 RAG 后端 API 服务")
    app.set_html(BACKEND_STATUS_HTML)

    @app.get("/api/state")
    async def get_state(_: Dict[str, Any]) -> Dict[str, Any]:
        """初始化读取：返回当前激活模型、知识库总切片数、测试订单列表与已建售后工单列表"""
        return {"model": ws.client.active_model, "state": list_all_state(), "chunk_count": len(ws.rag.chunks)}

    @app.post("/api/add_doc")
    async def add_doc(payload: Dict[str, Any]) -> Dict[str, Any]:
        """在线热更新企业 SOP 文档：按自然段切分并实时重建 BM25 + TF-IDF 向量索引"""
        doc_id = f"SOP-CUSTOM-{len(ws.rag.chunks) + 1}"
        title = str(payload.get("title") or "自定义补充规定")
        content = str(payload.get("content") or "")
        added = ws.rag.add_document(doc_id, title, content)
        return {"ok": True, "doc_id": doc_id, "chunks_added": added}

    @app.sse("/api/chat_stream", method="POST")
    async def chat_stream(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
        """流式对话与业务执行端点：依次推送 rag_hits / tool_call / ticket_created / token / done 事件"""
        msg = str(payload.get("message") or "")
        async for evt in ws.handle_chat_stream(msg):
            yield evt

    return app


async def run_cli_demo(use_mock: bool = False) -> None:
    ws = OpsMindWorkspace(use_mock=use_mock)
    print("=" * 68)
    print(f"🎧 OpsMind 混合检索 RAG + 自动工单闭环演示 | 模型: {ws.client.active_model}")
    print(f"📚 已构建 Hybrid-RAG 知识切片数: {len(ws.rag.chunks)}")
    print("=" * 68)

    test_msg = "我是王哲，订单 ORD-20261110 买了 22 天了，推理盒子现在降价了，我还能申请价保退差价吗？如果可以请帮我直接建工单！"
    print(f"\n👤 客户提问: {test_msg}\n")
    async for evt in ws.handle_chat_stream(test_msg):
        et, d = evt["event"], evt["data"]
        if et == "rag_hits":
            print(f"🔍 [Hybrid-RAG 检索 `{d['query']}`] 命中 Top-{len(d['hits'])}:")
            for h in d["hits"]:
                print(f"   - [{h['chunk_id']}] {h['title']} (RRF={h['rrf_score']}, BM25={h['bm25_score']})")
        elif et == "tool_call":
            print(f"📦 [订单系统查询] {d['args']} -> {d['result']}")
        elif et == "ticket_created":
            print(f"🎫 [成功写入 SQLite 工单] 单号={d['ticket_id']} | 优先级={d['priority']} | 退差额=¥{d['refund_amount']}")
        elif et == "token":
            print(d["text"], end="", flush=True)
        elif et == "done":
            print(f"\n\n✅ 流程完成（当前工单总数: {len(d['state']['tickets'])}，模型: {d['model']}）")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OpsMind - Hybrid RAG & Support Ticket Agent")
    parser.add_argument("--cli", action="store_true", help="在终端运行全流程演示")
    parser.add_argument("--mock", action="store_true", help="离线模拟模式")
    parser.add_argument("--port", type=int, default=8002, help="Web 端口 (默认 8002)")
    args = parser.parse_args()

    if args.cli:
        asyncio.run(run_cli_demo(use_mock=args.mock))
    else:
        web_app = build_web_app(use_mock=args.mock)
        asyncio.run(web_app.serve(port=args.port))
