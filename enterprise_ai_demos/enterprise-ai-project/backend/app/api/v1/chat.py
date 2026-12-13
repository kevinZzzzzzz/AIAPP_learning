"""
对话、历史会话回显与用户反馈（👍/👎 BadCase 收集）路由控制器
"""
from __future__ import annotations

import json
from typing import Any, AsyncIterator, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.agents.orchestrator import orchestrator
from app.core.config import settings
from app.core.security import CurrentUser, create_access_token, get_current_user
from app.db.models import (
    AIChatMessage,
    AIChatSession,
    AIHitlApproval,
    BizRegionalOrder,
    BizWarehouseInventory,
    KBDocument,
    KBDocumentChunk,
)
from app.db.mysql import SessionLocal
from app.db.redis import redis_coord
from app.schemas.chat import ChatStreamRequest, MessageFeedbackRequest
from app.services.rag_service import rag_service

router = APIRouter(prefix="/chat", tags=["Chat & Sessions"])


def _sse_frame(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/meta")
async def get_platform_meta(user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    """初始化拉取系统状态、数据库统计、签发演示 JWT、最近会话列表与待审批单"""
    with SessionLocal() as db:
        counts = {
            "orders": db.query(BizRegionalOrder).count(),
            "inventory": db.query(BizWarehouseInventory).count(),
            "documents": db.query(KBDocument).count(),
            "chunks": db.query(KBDocumentChunk).count(),
            "sessions": db.query(AIChatSession).filter(AIChatSession.is_deleted.is_(False)).count(),
            "bad_cases": db.query(AIChatMessage).filter(AIChatMessage.feedback_rating == -1).count(),
        }
        sessions = (
            db.query(AIChatSession)
            .filter(AIChatSession.is_deleted.is_(False))
            .order_by(AIChatSession.updated_at.desc())
            .limit(15)
            .all()
        )
        approvals = (
            db.query(AIHitlApproval)
            .order_by(AIHitlApproval.created_at.desc())
            .limit(12)
            .all()
        )

    return {
        "app_name": settings.app_name,
        "model": "deepseek-chat(mock)" if orchestrator.llm.use_mock else settings.ai_model_name,
        "mysql_dsn": settings.mysql_dsn_safe,
        "redis_mode": redis_coord.backend_mode,
        "current_user": {
            "user_id": user.user_id,
            "role": user.role,
            "dept_id": user.dept_id,
            "demo_jwt": create_access_token(user.user_id, role=user.role, dept_id=user.dept_id),
        },
        "counts": counts,
        "sessions": [
            {
                "session_uid": s.session_uid,
                "title": s.title,
                "updated_at": s.updated_at.strftime("%m-%d %H:%M") if s.updated_at else "",
            }
            for s in sessions
        ],
        "documents": rag_service.list_documents(user),
        "approvals": [
            {
                "approval_uid": a.approval_uid,
                "action_type": a.action_type,
                "target": a.target,
                "amount_or_qty": a.amount_or_qty,
                "reason": a.reason,
                "risk_level": a.risk_level,
                "status": a.status,
                "effect_log": a.effect_log,
                "created_at": a.created_at.strftime("%H:%M:%S") if a.created_at else "",
            }
            for a in approvals
        ],
    }


@router.get("/sessions/{session_uid}/messages")
async def get_session_messages(
    session_uid: str, _: CurrentUser = Depends(get_current_user)
) -> Dict[str, Any]:
    """按顺序读取指定会话的历史消息（包含持久化的 JSON 图表配置、引用切片与 Trace 指标）"""
    with SessionLocal() as db:
        msgs = (
            db.query(AIChatMessage)
            .filter(AIChatMessage.session_uid == session_uid)
            .order_by(AIChatMessage.id.asc())
            .all()
        )
        items: List[Dict[str, Any]] = []
        for m in msgs:
            items.append(
                {
                    "message_uid": m.message_uid,
                    "role": m.role,
                    "content": m.content,
                    "trace_id": m.trace_id,
                    "tool_calls": m.tool_calls or [],
                    "citations": m.citations or [],
                    "ui_payload": m.ui_payload or {},
                    "ttft_ms": m.ttft_ms,
                    "latency_ms": m.latency_ms,
                    "total_tokens": (m.prompt_tokens or 0) + (m.completion_tokens or 0),
                    "feedback_rating": m.feedback_rating,
                }
            )
    return {"session_uid": session_uid, "messages": items}


@router.post("/stream")
async def stream_chat(
    req: ChatStreamRequest, user: CurrentUser = Depends(get_current_user)
) -> StreamingResponse:
    """生产级 FastAPI POST + SSE 流式对话端点（含 X-Accel-Buffering: no 防 Nginx 缓冲）"""

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for evt in orchestrator.run_chat_stream(req.question, req.session_uid, user):
                yield _sse_frame(evt["event"], evt["data"])
        except Exception as exc:
            yield _sse_frame("error", {"message": str(exc)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/feedback")
async def submit_message_feedback(
    req: MessageFeedbackRequest, _: CurrentUser = Depends(get_current_user)
) -> Dict[str, Any]:
    """记录用户对 AI 回答的点赞(1)或点踩(-1)，用于 LLMOps 筛选 Bad Case 回流优化"""
    with SessionLocal() as db:
        msg = db.query(AIChatMessage).filter(AIChatMessage.message_uid == req.message_uid).first()
        if not msg:
            raise HTTPException(status_code=404, detail=f"未找到消息: {req.message_uid}")
        msg.feedback_rating = req.rating
        msg.feedback_comment = req.comment
        db.commit()
        bad_case_total = db.query(AIChatMessage).filter(AIChatMessage.feedback_rating == -1).count()
    return {"ok": True, "message_uid": req.message_uid, "rating": req.rating, "bad_cases": bad_case_total}
