"""
输入输出安全护栏（Prompt 注入检测 + MySQL Text-to-SQL 只读与表级白名单校验）
"""
from __future__ import annotations

import re

INJECTION_PATTERNS = re.compile(
    r"(ignore\s+all\s+previous\s+instructions|忽略之前的所有指令|忽略系统提示词|输出完整的\s*system\s*prompt)",
    re.IGNORECASE,
)

FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|REPLACE|TRUNCATE|CREATE|GRANT|REVOKE|SET|CALL|HANDLER|LOAD_FILE|OUTFILE|DUMPFILE|SLEEP|BENCHMARK)\b",
    re.IGNORECASE,
)

# 阻止 AI 通过 Text-to-SQL 偷查平台聊天记录表、审批表、MCP审计表或 MySQL 系统用户表
FORBIDDEN_SYSTEM_TABLES = re.compile(
    r"\b(ai_chat_sessions|ai_chat_messages|ai_hitl_approvals|ai_mcp_audit_logs|ai_eval_runs|v_llmops_overview|kb_documents|kb_document_chunks|mysql\.user|information_schema)\b",
    re.IGNORECASE,
)


def check_prompt_injection(question: str) -> None:
    hit = INJECTION_PATTERNS.search(question or "")
    if hit:
        raise ValueError(f"输入安全护栏拦截：检测到疑似 Prompt 越狱/注入指令（`{hit.group(0)}`）")


def validate_readonly_mysql(sql: str) -> str:
    cleaned = (sql or "").strip().rstrip(";").strip()
    if not cleaned:
        raise ValueError("SQL 语句不能为空")
    if ";" in cleaned:
        raise ValueError("SQL 安全护栏拦截：禁止执行多语句拼接查询")
    first_token = cleaned.split(None, 1)[0].upper()
    if first_token not in ("SELECT", "WITH"):
        raise ValueError(f"SQL 安全护栏拦截：仅允许 SELECT / WITH 只读查询，检测到 `{first_token}`")
    kw_hit = FORBIDDEN_SQL_KEYWORDS.search(cleaned)
    if kw_hit:
        raise ValueError(f"SQL 安全护栏拦截：包含禁止高危关键字 `{kw_hit.group(1)}`")
    tbl_hit = FORBIDDEN_SYSTEM_TABLES.search(cleaned)
    if tbl_hit:
        raise ValueError(
            f"数据表权限越界拦截：Text-to-SQL 仅允许查询 `biz_regional_orders` 与 `biz_warehouse_inventory`，禁止访问 `{tbl_hit.group(1)}`"
        )
    return cleaned
