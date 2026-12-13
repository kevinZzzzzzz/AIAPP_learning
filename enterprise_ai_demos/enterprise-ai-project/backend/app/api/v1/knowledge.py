"""
RAG 知识库文档管理与增量切片入库路由控制器（受 RBAC 管理员权限保护）
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends

from app.core.security import CurrentUser, get_current_user, require_admin
from app.schemas.chat import KnowledgeIngestRequest
from app.services.rag_service import rag_service

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base & RAG"])


@router.get("/docs")
async def list_kb_docs(user: CurrentUser = Depends(get_current_user)) -> Dict[str, Any]:
    return {"documents": rag_service.list_documents(user)}


@router.post("/ingest")
async def ingest_kb_doc(
    req: KnowledgeIngestRequest, admin_user: CurrentUser = Depends(require_admin)
) -> Dict[str, Any]:
    res = rag_service.ingest_document(
        title=req.title,
        category=req.category,
        dept_id=req.dept_id,
        content=req.content,
    )
    res["documents"] = rag_service.list_documents(admin_user)
    return res
