"""
Human-in-the-Loop 高危动作人工审批路由控制器（强制 RBAC Admin 角色校验 + MySQL 原子事务）
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import CurrentUser, get_current_user, require_admin
from app.db.models import AIHitlApproval, BizWarehouseInventory
from app.db.mysql import SessionLocal
from app.schemas.chat import HitlDecisionRequest

router = APIRouter(prefix="/hitl", tags=["Human-in-the-Loop Approvals"])


def _serialize_approvals(db) -> list[Dict[str, Any]]:
    rows = db.query(AIHitlApproval).order_by(AIHitlApproval.created_at.desc()).limit(12).all()
    return [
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
        for a in rows
    ]


@router.get("/approvals")
async def list_approvals(_: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    with SessionLocal() as db:
        return {"approvals": _serialize_approvals(db)}


@router.post("/decide")
async def decide_approval(
    req: HitlDecisionRequest, admin_user: CurrentUser = Depends(require_admin)
) -> Dict[str, Any]:
    """仅 admin 角色可批准或驳回高危提案；批准跨仓调拨时在同一个 MySQL 事务中更新仓库库存"""
    with SessionLocal() as db:
        item = db.query(AIHitlApproval).filter(AIHitlApproval.approval_uid == req.approval_uid).first()
        if not item:
            raise HTTPException(status_code=404, detail=f"未找到审批单: {req.approval_uid}")
        if item.status != "PENDING":
            raise HTTPException(status_code=400, detail=f"审批单已处于终态 `{item.status}`，请勿重复操作（幂等保护）")

        item.status = req.decision
        item.reviewer_id = admin_user.user_id
        item.decided_at = datetime.now()

        if req.decision == "APPROVED":
            if item.action_type == "emergency_transfer":
                qty = int(item.amount_or_qty)
                sz_inv = db.query(BizWarehouseInventory).filter(BizWarehouseInventory.id == 2).first()
                sh_inv = db.query(BizWarehouseInventory).filter(BizWarehouseInventory.id == 1).first()
                if sz_inv:
                    sz_inv.stock_qty += qty
                    sz_inv.backlog_orders = max(0, sz_inv.backlog_orders - min(sz_inv.backlog_orders, qty // 2))
                if sh_inv and sh_inv.stock_qty >= qty:
                    sh_inv.stock_qty -= qty
                item.effect_log = f"已由 {admin_user.user_id} 批准：上海总仓调出 {qty} 台 -> 深圳仓最新库存 {sz_inv.stock_qty if sz_inv else qty} 台"
            else:
                item.effect_log = f"已由 {admin_user.user_id} 批准：正式签发 ¥{item.amount_or_qty} VIP 履约关怀代金券"
        else:
            item.effect_log = f"已由 {admin_user.user_id} 驳回该提案，未发生库存或资金变动"

        db.commit()
        return {
            "ok": True,
            "approval_uid": item.approval_uid,
            "status": item.status,
            "effect_log": item.effect_log,
            "approvals": _serialize_approvals(db),
        }
