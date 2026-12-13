"""
Pydantic v2 请求入参强校验模型（涵盖对话、反馈、知识入库、HITL 审批、MCP 热插拔与在线调试）
"""
from __future__ import annotations

from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field


class ChatStreamRequest(BaseModel):
    session_uid: Optional[str] = Field(default=None, description="会话唯一ID，不传则自动新建会话")
    question: str = Field(..., min_length=1, max_length=2000, description="用户提问内容")


class MessageFeedbackRequest(BaseModel):
    message_uid: str = Field(..., min_length=3, max_length=64, description="消息唯一ID")
    rating: Literal[1, -1, 0] = Field(..., description="1点赞 / -1点踩(进入BadCase池) / 0取消")
    comment: Optional[str] = Field(default=None, max_length=500, description="点踩原因补充")


class KnowledgeIngestRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200, description="制度标题")
    category: str = Field(default="企业规范", max_length=64, description="制度分类")
    dept_id: Literal["ALL", "OPS", "FINANCE"] = Field(
        default="ALL", description="可见部门权限（ALL全员 / OPS供应链 / FINANCE仅财务与Admin）"
    )
    content: str = Field(..., min_length=10, max_length=20000, description="文档正文（支持多段双换行切分）")


class HitlDecisionRequest(BaseModel):
    approval_uid: str = Field(..., min_length=3, max_length=64, description="待审批单号")
    decision: Literal["APPROVED", "REJECTED"] = Field(..., description="批准执行或驳回")


class McpToggleRequest(BaseModel):
    server_id: str = Field(..., min_length=2, max_length=64, description="MCP Server ID")
    enabled: bool = Field(..., description="是否启用该 MCP Server")


class McpDebugCallRequest(BaseModel):
    tool_name: str = Field(..., min_length=2, max_length=64, description="要在线调试的 MCP 工具名")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="工具 JSON 参数")


class McpReadResourceRequest(BaseModel):
    server_id: str = Field(..., min_length=2, max_length=64, description="MCP Server ID")
    uri: str = Field(..., min_length=4, max_length=200, description="MCP Resource URI")
