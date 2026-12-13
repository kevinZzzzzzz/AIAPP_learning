-- =================================================================================
-- Enterprise AI Copilot Platform —— DBeaver 专用 MySQL 建库、9 张生产表与统计视图脚本
-- 说明：
-- 1. 启动 FastAPI (`python3 -m app.main`) 时会自动连接本地 MySQL 创建此库、9 张表、视图并灌入种子数据；
-- 2. 你也可以在 DBeaver 中直接打开本文件预览 ER 关系、执行建库或执行底部运营排查 SQL。
-- =================================================================================

CREATE DATABASE IF NOT EXISTS `enterprise_ai_prod`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `enterprise_ai_prod`;

-- DBeaver 常用联调观测查询示例（启动后端并对话几次后可直接选中运行）：
-- 1) 查看 LLMOps 每日 Token 消耗、平均首字延迟(TTFT)与点踩 BadCase 统计视图：
--    SELECT * FROM v_llmops_overview;
-- 2) 查看 MCP 总线（含 stdio 独立子进程 JSON-RPC 2.0）的每一次工具调用耗时与入参审计：
--    SELECT trace_id, server_id, transport, tool_name, caller_agent, user_role, is_success, cost_ms, created_at
--    FROM ai_mcp_audit_logs ORDER BY id DESC LIMIT 20;
-- 3) 查看被用户点踩(-1)的所有 BadCase 消息及对应 Trace：
--    SELECT message_uid, trace_id, content, feedback_comment, ttft_ms, created_at
--    FROM ai_chat_messages WHERE feedback_rating = -1 ORDER BY id DESC;
-- 4) 查看 HITL 跨仓调拨审批前后深圳仓与上海总仓的实时库存变化：
--    SELECT * FROM biz_warehouse_inventory;
