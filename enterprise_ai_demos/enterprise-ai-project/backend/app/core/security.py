"""
企业级身份认证与 RBAC 角色权限校验（FastAPI Depends 依赖注入）
==============================================================
支持两种模式：
1. 标准 HMAC-SHA256 签名 Bearer Token 校验；
2. 本地开发联调快捷头（`X-User-Id` / `X-User-Role` / `X-Dept-Id`），方便在前端一键切换「管理员 admin」与「普通员工 analyst」
   直观体验：RAG 部门权限过滤（Pre-filtering）与 HITL 高危审批的 RBAC 拦截！
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, Header, HTTPException, status

from app.core.config import settings


@dataclass
class CurrentUser:
    user_id: str
    tenant_id: str
    role: str       # "admin" (拥有审批与全库权限) | "analyst" (仅拥有业务查询与本部门文档权限)
    dept_id: str    # "ALL" | "OPS" | "FINANCE"


def create_access_token(user_id: str, role: str = "admin", dept_id: str = "OPS", ttl_sec: int = 86400) -> str:
    """签发轻量级 JWT 兼容签名 Token（零额外 C 依赖）"""
    payload = {
        "sub": user_id,
        "role": role,
        "dept": dept_id,
        "tenant": "default",
        "exp": int(time.time()) + ttl_sec,
    }
    body_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8").rstrip("=")
    sig = hmac.new(settings.jwt_secret_key.encode("utf-8"), body_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{body_b64}.{sig}"


def _verify_token(token: str) -> Optional[CurrentUser]:
    if "." not in token:
        return None
    body_b64, sig = token.split(".", 1)
    expected = hmac.new(settings.jwt_secret_key.encode("utf-8"), body_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    padding = "=" * (-len(body_b64) % 4)
    data = json.loads(base64.urlsafe_b64decode(body_b64 + padding).decode("utf-8"))
    if int(data.get("exp", 0)) < int(time.time()):
        return None
    return CurrentUser(
        user_id=str(data.get("sub", "u_admin")),
        tenant_id=str(data.get("tenant", "default")),
        role=str(data.get("role", "admin")),
        dept_id=str(data.get("dept", "OPS")),
    )


async def get_current_user(
    authorization: Optional[str] = Header(default=None),
    x_user_id: Optional[str] = Header(default=None),
    x_user_role: Optional[str] = Header(default=None),
    x_dept_id: Optional[str] = Header(default=None),
) -> CurrentUser:
    """FastAPI 路由统一鉴权依赖项"""
    if authorization and authorization.lower().startswith("bearer "):
        raw_token = authorization.split(" ", 1)[1].strip()
        verified = _verify_token(raw_token)
        if verified:
            # 允许前端在演示台通过 X-User-Role 动态切换体验 RBAC 权限拦截
            if x_user_role in ("admin", "analyst"):
                verified.role = x_user_role
            if x_dept_id:
                verified.dept_id = x_dept_id
            return verified

    role = x_user_role if x_user_role in ("admin", "analyst") else "admin"
    return CurrentUser(
        user_id=x_user_id or ("u_admin_01" if role == "admin" else "u_analyst_02"),
        tenant_id="default",
        role=role,
        dept_id=x_dept_id or ("ALL" if role == "admin" else "OPS"),
    )


async def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """高危操作（如 HITL 人工审批同意/驳回、上传全公司级 SOP）强制要求 admin 角色"""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"RBAC 权限拦截：当前角色 `{user.role}` 无权执行高危审批或知识库写入，请切换为 `admin` 管理员角色。",
        )
    return user
