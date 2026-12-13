"""
LLMOps 可观测指标、BadCase 回流池与自动化基准评测集（Golden Dataset）路由控制器
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends
from sqlalchemy import func

from app.core.security import CurrentUser, get_current_user
from app.db.models import AIChatMessage, AIEvalRun, AIMcpAuditLog
from app.db.mysql import SessionLocal
from app.services.eval_service import run_golden_benchmark_suite

router = APIRouter(prefix="/eval", tags=["LLMOps & Evaluation"])


def get_llmops_dashboard_data() -> Dict[str, Any]:
    with SessionLocal() as db:
        agg = (
            db.query(
                func.count(AIChatMessage.id),
                func.avg(AIChatMessage.ttft_ms),
                func.avg(AIChatMessage.latency_ms),
                func.sum(AIChatMessage.prompt_tokens + AIChatMessage.completion_tokens),
            )
            .filter(AIChatMessage.role == "assistant")
            .first()
        )
        total_replies = int(agg[0] or 0) if agg else 0
        avg_ttft = round(float(agg[1] or 0), 1) if agg else 0.0
        avg_lat = round(float(agg[2] or 0), 1) if agg else 0.0
        sum_tokens = int(agg[3] or 0) if agg else 0

        mcp_total = db.query(AIMcpAuditLog).count()
        mcp_ok = db.query(AIMcpAuditLog).filter(AIMcpAuditLog.is_success.is_(True)).count()

        bad_cases = (
            db.query(AIChatMessage)
            .filter(AIChatMessage.feedback_rating == -1)
            .order_by(AIChatMessage.id.desc())
            .limit(10)
            .all()
        )

        eval_runs = db.query(AIEvalRun).order_by(AIEvalRun.id.desc()).limit(8).all()

        return {
            "summary": {
                "total_replies": total_replies,
                "avg_ttft_ms": avg_ttft,
                "avg_latency_ms": avg_lat,
                "total_tokens": sum_tokens,
                "mcp_calls": mcp_total,
                "mcp_success_rate": round(mcp_ok * 100.0 / mcp_total, 1) if mcp_total else 100.0,
            },
            "bad_cases": [
                {
                    "message_uid": b.message_uid,
                    "session_uid": b.session_uid,
                    "trace_id": b.trace_id,
                    "excerpt": (b.content or "")[:140],
                    "comment": b.feedback_comment or "用户点踩待复盘",
                    "ttft_ms": b.ttft_ms,
                    "created_at": b.created_at.strftime("%m-%d %H:%M") if b.created_at else "",
                }
                for b in bad_cases
            ],
            "eval_runs": [
                {
                    "run_uid": r.run_uid,
                    "triggered_by": r.triggered_by,
                    "total_cases": r.total_cases,
                    "passed_cases": r.passed_cases,
                    "pass_rate": r.pass_rate,
                    "duration_ms": r.duration_ms,
                    "case_details": r.case_details or [],
                    "created_at": r.created_at.strftime("%m-%d %H:%M:%S") if r.created_at else "",
                }
                for r in eval_runs
            ],
        }


@router.get("/dashboard")
async def llmops_dashboard(_: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    return get_llmops_dashboard_data()


@router.post("/run")
async def trigger_benchmark_eval(user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    report = await run_golden_benchmark_suite(triggered_by=f"{user.user_id}({user.role})")
    return {
        "latest_run": report,
        "dashboard": get_llmops_dashboard_data(),
    }
