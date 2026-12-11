import http, { streamAgentSSE, type SSEHandlers } from '@/http';
import type { HitlApprovalItem, MCPServerInfo, NexusMetaResponse, SopDocItem } from '@/type/common';

export default {
  /** 获取模型、MCP Server 插件注册表、专职 Agent 清单、审批单与 SOP 知识库 */
  async getMeta(): Promise<NexusMetaResponse> {
    return await http.get<NexusMetaResponse>('/api/meta');
  },

  /** 在线热插拔（启用 / 禁用）任意 MCP Server */
  async toggleMcpServer(server_id: string, enabled: boolean): Promise<{ ok: boolean; mcp_servers: MCPServerInfo[] }> {
    return await http.post('/api/mcp/toggle', { server_id, enabled });
  },

  /** Human-in-the-Loop 批准或驳回高危运营动作提案 */
  async decideHitl(
    action_id: string,
    decision: 'APPROVED' | 'REJECTED'
  ): Promise<{ ok: boolean; effect: string; approvals: HitlApprovalItem[] }> {
    return await http.post('/api/hitl/decide', { action_id, decision });
  },

  /** 在线热入库一条企业 SOP 制度并实时重建 BM25 + 向量混合索引 */
  async ingestKnowledge(
    title: string,
    category: string,
    content: string
  ): Promise<{ ok: boolean; error?: string; sops?: SopDocItem[] }> {
    return await http.post('/api/knowledge/ingest', { title, category, content });
  },

  /** 发起 Supervisor + 多专职 Agent 并发协同 SSE 对话流 */
  async chatStream(
    question: string,
    session_id: string,
    handlers: SSEHandlers,
    signal?: AbortSignal
  ): Promise<void> {
    return await streamAgentSSE('/api/chat_stream', { question, session_id }, handlers, signal);
  },
};

