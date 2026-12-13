import http from '@/http/request';
import { postSSEStream, type SSECallbacks } from '@/http/sse';

export default {
  getMeta: () => http.get('/api/v1/chat/meta'),

  getSessionMessages: (sessionUid: string) =>
    http.get(`/api/v1/chat/sessions/${encodeURIComponent(sessionUid)}/messages`),

  submitFeedback: (message_uid: string, rating: 1 | -1 | 0, comment?: string) =>
    http.post('/api/v1/chat/feedback', { message_uid, rating, comment }),

  ingestDocument: (payload: { title: string; category: string; dept_id: string; content: string }) =>
    http.post('/api/v1/knowledge/ingest', payload),

  decideApproval: (approval_uid: string, decision: 'APPROVED' | 'REJECTED') =>
    http.post('/api/v1/hitl/decide', { approval_uid, decision }),

  getMcpServers: () => http.get('/api/v1/mcp/servers'),

  toggleMcpServer: (server_id: string, enabled: boolean) =>
    http.post('/api/v1/mcp/toggle', { server_id, enabled }),

  debugCallMcpTool: (tool_name: string, arguments_obj: Record<string, unknown>) =>
    http.post('/api/v1/mcp/test_tool', { tool_name, arguments: arguments_obj }),

  readMcpResource: (server_id: string, uri: string) =>
    http.post('/api/v1/mcp/read_resource', { server_id, uri }),

  getLlmopsDashboard: () => http.get('/api/v1/eval/dashboard'),

  runBenchmarkEval: () => http.post('/api/v1/eval/run', {}),

  streamChat: (
    question: string,
    session_uid: string | null,
    callbacks: SSECallbacks,
    signal?: AbortSignal
  ) => postSSEStream('/api/v1/chat/stream', { question, session_uid }, callbacks, signal),
};
